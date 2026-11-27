import hashlib
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any
import numpy as np
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.models.retrieval import ParsedQuery, RetrievedCandidate
from src.backend.retrieval.lexical import STOPWORDS
from src.backend.telemetry import telemetry, workspace_cache

CONCEPT_ANCHORS: list[tuple[str, set[str]]] = [
    ("concept_complete", {"done", "finished", "finish", "completed", "complete", "merged", "ready", "khatam", "khatm"}),
    ("concept_pending", {"pending", "remaining", "incomplete", "left", "bacha", "baaki", "ruka"}),
    ("concept_unassigned", {"unassigned", "nobody", "none", "open", "orphan", "koi nahi", "kisi ke paas nahi"}),
    ("concept_cancelled", {"cancelled", "canceled", "dropped", "drop", "scrapped", "scrap", "rejected"}),
    ("concept_decision", {"decision", "decided", "decide", "final", "agreed", "confirmed", "faisla", "pakka"}),
    ("concept_reversal", {"changed", "reversed", "reversal", "switched", "swapped", "badla", "replace", "replaced"}),
    ("concept_auth", {"auth", "authentication", "login", "signup"}),
    ("concept_db", {"db", "database", "schema", "postgres", "postgresql", "sqlite", "tables", "table"}),
    ("concept_deploy", {"deploy", "deployment", "deployed", "hosting", "host", "server", "live"}),
    ("concept_deadline", {"deadline", "deadlines", "due", "date", "target", "tak", "prepone", "preponed"}),
    ("concept_owner", {"owner", "responsible", "assigned", "handling", "owns", "kaun", "kiska", "kiski", "paas"}),
    ("concept_payment", {"payment", "payments", "checkout", "webhook", "kyc", "upi", "qr"}),
]

class LocalSubwordHinglishEmbedder:
    """
    Zero-download, deterministic multilingual subword + concept-bridge dense embedder.
    Projects word tokens, character 3-5 n-grams (for Hinglish spelling variants),
    and semantic concept anchors into an L2-normalized dense float32 vector.
    """
    model_name = "local-subword-hinglish-v1"
    model_version = "1.0"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def _hash_feature(self, feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        idx = val % self.dim
        sign = 1.0 if ((val >> 16) & 1) == 0 else -1.0
        return idx, sign

    def encode(self, texts: list[str]) -> np.ndarray:
        mat = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row_i, text in enumerate(texts):
            low = text.lower()
            all_words = re.findall(r"[a-zA-Z0-9_]+", low)
            words = [w for w in all_words if w not in STOPWORDS and len(w) >= 2]
            if not all_words:
                continue

            # 1. Word unigrams (weight 1.5)
            for w in words:
                idx, sign = self._hash_feature(f"w:{w}")
                mat[row_i, idx] += sign * 1.5

                # 2. Character 3-4 grams inside word boundaries (handles Hinglish spelling variants)
                padded = f"<{w}>"
                for n in (3, 4):
                    if len(padded) >= n:
                        for i in range(len(padded) - n + 1):
                            ng = padded[i:i + n]
                            idx, sign = self._hash_feature(f"c{n}:{ng}")
                            mat[row_i, idx] += sign * 0.6

            # 3. Cross-lingual concept bridge anchors (weight 2.0)
            word_set = set(all_words)
            for concept_name, anchor_words in CONCEPT_ANCHORS:
                if word_set.intersection(anchor_words) or any(aw in low for aw in anchor_words if " " in aw):
                    idx, sign = self._hash_feature(concept_name)
                    mat[row_i, idx] += sign * 2.0

            norm = np.linalg.norm(mat[row_i])
            if norm > 0:
                mat[row_i] /= norm
        return mat


class LocalTransformerEmbedder:
    """
    Optional local HuggingFace Transformer embedder using locally cached models only.
    Never downloads multi-hundred-MB models implicitly at startup.
    """
    def __init__(self, model_name: str):
        from transformers import AutoTokenizer, AutoModel
        import torch
        self.model_name = model_name
        self.model_version = "1.0"
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
        self.model = AutoModel.from_pretrained(model_name, local_files_only=True)
        self.model.eval()
        self.dim = int(self.model.config.hidden_size)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        with self.torch.no_grad():
            encoded = self.tokenizer(
                texts, padding=True, truncation=True, max_length=256, return_tensors="pt"
            )
            outputs = self.model(**encoded)
            hidden = outputs.last_hidden_state
            mask = encoded["attention_mask"].unsqueeze(-1).expand(hidden.size()).float()
            summed = (hidden * mask).sum(dim=1)
            counts = mask.sum(dim=1).clamp(min=1e-9)
            vecs = (summed / counts).cpu().numpy().astype(np.float32)
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            return vecs / norms


_EMBEDDER_CACHE: dict[str, Any] = {}

def get_embedder(provider: str | None = None, model_name: str | None = None, dim: int | None = None):
    prov = provider or settings.EMBEDDING_PROVIDER
    mname = model_name or settings.EMBEDDING_MODEL
    edim = dim or settings.EMBEDDING_DIM
    cache_key = f"{prov}:{mname}:{edim}"
    if cache_key in _EMBEDDER_CACHE:
        return _EMBEDDER_CACHE[cache_key]

    if prov == "local_transformer":
        emb = LocalTransformerEmbedder(mname)
    else:
        emb = LocalSubwordHinglishEmbedder(dim=edim)
    _EMBEDDER_CACHE[cache_key] = emb
    return emb


class DenseRetriever:
    @staticmethod
    def sync_workspace_embeddings(workspace_id: str, embedder=None) -> int:
        """
        Incrementally computes and persists embeddings in bounded batches (EMBEDDING_BATCH_SIZE)
        for active messages and document blocks lacking vectors for (model_name, model_version).
        Returns count of newly embedded items.
        """
        t0 = time.perf_counter()
        emb = embedder or get_embedder()
        now = datetime.now(timezone.utc).isoformat()
        batch_size = max(32, settings.EMBEDDING_BATCH_SIZE)
        added = 0

        with get_db() as conn:
            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT m.id, m.source_id, m.sender, m.content
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                LEFT JOIN message_embeddings e
                    ON e.message_id = m.id
                    AND e.workspace_id = m.workspace_id
                    AND e.model_name = ?
                    AND e.model_version = ?
                WHERE m.workspace_id = ?
                  AND m.is_deleted = 0
                  AND m.is_system = 0
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                  AND e.id IS NULL
                """,
                (emb.model_name, emb.model_version, workspace_id)
            )
            missing_msgs = cursor.fetchall()

            for start in range(0, len(missing_msgs), batch_size):
                chunk = missing_msgs[start:start + batch_size]
                texts = [f"{r['sender'] or ''}: {r['content']}" for r in chunk]
                vectors = emb.encode(texts)
                rows_to_insert = [
                    (
                        str(uuid.uuid4()), workspace_id, r["source_id"], r["id"],
                        emb.model_name, emb.model_version, emb.dim, vec.tobytes(), now
                    )
                    for r, vec in zip(chunk, vectors)
                ]
                cursor.executemany(
                    """
                    INSERT INTO message_embeddings (
                        id, workspace_id, source_id, message_id, block_id,
                        model_name, model_version, dim, vector_blob, recorded_at
                    ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )
                added += len(rows_to_insert)

            cursor.execute(
                """
                SELECT b.id, b.source_id, b.heading, b.content
                FROM document_blocks b
                JOIN sources s ON s.id = b.source_id
                LEFT JOIN message_embeddings e
                    ON e.block_id = b.id
                    AND e.workspace_id = b.workspace_id
                    AND e.model_name = ?
                    AND e.model_version = ?
                WHERE b.workspace_id = ?
                  AND (s.current_version_id IS NULL OR b.source_version_id = s.current_version_id)
                  AND e.id IS NULL
                """,
                (emb.model_name, emb.model_version, workspace_id)
            )
            missing_blocks = cursor.fetchall()

            for start in range(0, len(missing_blocks), batch_size):
                chunk = missing_blocks[start:start + batch_size]
                texts = [f"{r['heading'] or ''}: {r['content']}" for r in chunk]
                vectors = emb.encode(texts)
                rows_to_insert = [
                    (
                        str(uuid.uuid4()), workspace_id, r["source_id"], r["id"],
                        emb.model_name, emb.model_version, emb.dim, vec.tobytes(), now
                    )
                    for r, vec in zip(chunk, vectors)
                ]
                cursor.executemany(
                    """
                    INSERT INTO message_embeddings (
                        id, workspace_id, source_id, message_id, block_id,
                        model_name, model_version, dim, vector_blob, recorded_at
                    ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)
                    """,
                    rows_to_insert,
                )
                added += len(rows_to_insert)

        if added > 0:
            workspace_cache.invalidate_workspace(workspace_id)
        telemetry.record_timing("embed_sync_ms", round((time.perf_counter() - t0) * 1000, 3))
        return added

    @staticmethod
    def retrieve(
        workspace_id: str,
        parsed_query: ParsedQuery,
        top_k: int = 20,
        embedder=None
    ) -> list[RetrievedCandidate]:
        emb = embedder or get_embedder()
        cfg_key = f"{emb.model_name}:{emb.model_version}"
        _, _, already_synced = workspace_cache.get(workspace_id, "embeddings_synced", "ok", cfg_key)
        if not already_synced:
            DenseRetriever.sync_workspace_embeddings(workspace_id, emb)
            workspace_cache.put(
                workspace_id,
                workspace_cache.get_data_version(workspace_id),
                "embeddings_synced",
                "ok",
                cfg_key,
                True,
            )

        q_vec = emb.encode([parsed_query.normalized_query])[0]
        if np.linalg.norm(q_vec) == 0:
            return []

        msg_clauses = [
            "e.workspace_id = ?",
            "e.model_name = ?",
            "e.model_version = ?",
            "m.is_deleted = 0",
            "(s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)"
        ]
        msg_params: list[Any] = [workspace_id, emb.model_name, emb.model_version]

        blk_clauses = [
            "e.workspace_id = ?",
            "e.model_name = ?",
            "e.model_version = ?",
            "(s.current_version_id IS NULL OR b.source_version_id = s.current_version_id)"
        ]
        blk_params: list[Any] = [workspace_id, emb.model_name, emb.model_version]

        if parsed_query.source_ids:
            ph = ",".join("?" for _ in parsed_query.source_ids)
            msg_clauses.append(f"m.source_id IN ({ph})")
            msg_params.extend(parsed_query.source_ids)
            blk_clauses.append(f"b.source_id IN ({ph})")
            blk_params.extend(parsed_query.source_ids)

        if parsed_query.source_type:
            msg_clauses.append("s.file_type = ?")
            msg_params.append(parsed_query.source_type)
            blk_clauses.append("s.file_type = ?")
            blk_params.append(parsed_query.source_type)

        if parsed_query.senders:
            ph = ",".join("?" for _ in parsed_query.senders)
            msg_clauses.append(f"m.sender IN ({ph})")
            msg_params.extend(parsed_query.senders)

        if parsed_query.date_range:
            if parsed_query.date_range.start_iso:
                msg_clauses.append("m.occurred_at >= ?")
                msg_params.append(parsed_query.date_range.start_iso)
            if parsed_query.date_range.end_iso:
                msg_clauses.append("m.occurred_at <= ?")
                msg_params.append(parsed_query.date_range.end_iso)

        scored: list[tuple[float, RetrievedCandidate]] = []
        unfiltered = not (parsed_query.source_ids or parsed_query.source_type or parsed_query.senders or parsed_query.date_range)

        if unfiltered:
            cached_bundle, ver, hit = workspace_cache.get(workspace_id, "dense_matrix", "full", cfg_key)
            if hit and cached_bundle is not None:
                m_mat, m_meta, b_mat, b_meta = cached_bundle
                if m_mat is not None and len(m_meta) > 0:
                    sims = m_mat @ q_vec
                    top_idx = np.argsort(-sims)[:max(top_k * 3, 40)]
                    for idx in top_idx:
                        sim_val = float(sims[idx])
                        if sim_val >= 0.25:
                            r = m_meta[int(idx)]
                            scored.append((
                                sim_val,
                                RetrievedCandidate(
                                    target_type="message",
                                    source_id=r[0],
                                    source_filename=r[1],
                                    message_id=r[2],
                                    sender=r[3],
                                    occurred_at=r[4],
                                    raw_timestamp=r[5],
                                    line_start=r[6],
                                    line_end=r[7],
                                    excerpt=r[8],
                                    dense_score=round(sim_val, 4),
                                    final_score=round(sim_val, 4),
                                    matched_routes=[f"dense_{emb.model_name}"]
                                )
                            ))
                if b_mat is not None and len(b_meta) > 0:
                    sims = b_mat @ q_vec
                    top_idx = np.argsort(-sims)[:max(top_k * 2, 25)]
                    for idx in top_idx:
                        sim_val = float(sims[idx])
                        if sim_val >= 0.25:
                            r = b_meta[int(idx)]
                            scored.append((
                                sim_val,
                                RetrievedCandidate(
                                    target_type="document_block",
                                    source_id=r[0],
                                    source_filename=r[1],
                                    block_id=r[2],
                                    page_number=r[3],
                                    slide_number=r[4],
                                    sheet_name=r[5],
                                    cell_range=r[6],
                                    heading=r[7],
                                    excerpt=r[8],
                                    dense_score=round(sim_val, 4),
                                    final_score=round(sim_val, 4),
                                    matched_routes=[f"dense_{emb.model_name}"]
                                )
                            ))
                scored.sort(key=lambda x: x[0], reverse=True)
                return [item for _, item in scored[:top_k]]

        m_mat_cache = None
        m_meta_cache: list[tuple] = []
        b_mat_cache = None
        b_meta_cache: list[tuple] = []

        with get_db() as conn:
            cursor = conn.cursor()

            # 1. Message embeddings
            cursor.execute(
                f"""
                SELECT
                    e.vector_blob, e.dim,
                    m.id AS message_id, m.source_id, s.filename AS source_filename,
                    m.sender, m.occurred_at, m.raw_timestamp, m.line_start, m.line_end, m.content
                FROM message_embeddings e
                JOIN messages m ON m.id = e.message_id
                JOIN sources s ON s.id = m.source_id
                WHERE {' AND '.join(msg_clauses)}
                """,
                msg_params
            )
            msg_rows = cursor.fetchall()
            if msg_rows:
                mat = np.vstack([np.frombuffer(r["vector_blob"], dtype=np.float32) for r in msg_rows])
                if unfiltered:
                    m_mat_cache = mat
                    m_meta_cache = [
                        (
                            r["source_id"], r["source_filename"], r["message_id"],
                            r["sender"], r["occurred_at"], r["raw_timestamp"],
                            r["line_start"], r["line_end"], r["content"]
                        )
                        for r in msg_rows
                    ]
                sims = mat @ q_vec
                top_idx = np.argsort(-sims)[:max(top_k * 3, 40)]
                for idx in top_idx:
                    sim_val = float(sims[idx])
                    if sim_val >= 0.25:
                        r = msg_rows[int(idx)]
                        scored.append((
                            sim_val,
                            RetrievedCandidate(
                                target_type="message",
                                source_id=r["source_id"],
                                source_filename=r["source_filename"],
                                message_id=r["message_id"],
                                sender=r["sender"],
                                occurred_at=r["occurred_at"],
                                raw_timestamp=r["raw_timestamp"],
                                line_start=r["line_start"],
                                line_end=r["line_end"],
                                excerpt=r["content"],
                                dense_score=round(sim_val, 4),
                                final_score=round(sim_val, 4),
                                matched_routes=[f"dense_{emb.model_name}"]
                            )
                        ))

            # 2. Document block embeddings (when not restricted by chat sender/date)
            if not parsed_query.senders and not parsed_query.date_range:
                cursor.execute(
                    f"""
                    SELECT
                        e.vector_blob, e.dim,
                        b.id AS block_id, b.source_id, s.filename AS source_filename,
                        b.page_number, b.slide_number, b.sheet_name, b.cell_range, b.heading, b.content
                    FROM message_embeddings e
                    JOIN document_blocks b ON b.id = e.block_id
                    JOIN sources s ON s.id = b.source_id
                    WHERE {' AND '.join(blk_clauses)}
                    """,
                    blk_params
                )
                blk_rows = cursor.fetchall()
                if blk_rows:
                    mat = np.vstack([np.frombuffer(r["vector_blob"], dtype=np.float32) for r in blk_rows])
                    if unfiltered:
                        b_mat_cache = mat
                        b_meta_cache = [
                            (
                                r["source_id"], r["source_filename"], r["block_id"],
                                r["page_number"], r["slide_number"], r["sheet_name"],
                                r["cell_range"], r["heading"], r["content"]
                            )
                            for r in blk_rows
                        ]
                    sims = mat @ q_vec
                    top_idx = np.argsort(-sims)[:max(top_k * 2, 25)]
                    for idx in top_idx:
                        sim_val = float(sims[idx])
                        if sim_val >= 0.25:
                            r = blk_rows[int(idx)]
                            scored.append((
                                sim_val,
                                RetrievedCandidate(
                                    target_type="document_block",
                                    source_id=r["source_id"],
                                    source_filename=r["source_filename"],
                                    block_id=r["block_id"],
                                    page_number=r["page_number"],
                                    slide_number=r["slide_number"],
                                    sheet_name=r["sheet_name"],
                                    cell_range=r["cell_range"],
                                    heading=r["heading"],
                                    excerpt=r["content"],
                                    dense_score=round(sim_val, 4),
                                    final_score=round(sim_val, 4),
                                    matched_routes=[f"dense_{emb.model_name}"]
                                )
                            ))

        if unfiltered:
            ver_now = workspace_cache.get_data_version(workspace_id)
            workspace_cache.put(
                workspace_id,
                ver_now,
                "dense_matrix",
                "full",
                cfg_key,
                (m_mat_cache, m_meta_cache, b_mat_cache, b_meta_cache),
            )

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:top_k]]
