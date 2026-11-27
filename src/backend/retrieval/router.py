import hashlib
import json
import re
import time
import uuid
from datetime import datetime, timezone
from src.backend.database import get_db
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.models.retrieval import (
    ParsedQuery,
    QueryIntent,
    TemporalMode,
    RetrievedCandidate,
    RetrievalStageTiming,
    RetrievalDebugResponse,
)
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.retrieval.query_parser import QueryParser
from src.backend.retrieval.structured import StructuredRetriever
from src.backend.retrieval.lexical import LexicalRetriever, LEXICAL_EQUIVALENCES
from src.backend.retrieval.dense import DenseRetriever, get_embedder
from src.backend.telemetry import telemetry, workspace_cache

RRF_K = 60

class RoutedRetriever:
    @staticmethod
    def _reciprocal_rank_fusion(
        lexical_list: list[RetrievedCandidate],
        dense_list: list[RetrievedCandidate],
    ) -> list[RetrievedCandidate]:
        """Merges lexical and dense ranked candidate lists using RRF (k=60)."""
        by_key: dict[str, RetrievedCandidate] = {}

        def key_for(c: RetrievedCandidate) -> str:
            return f"{c.target_type}:{c.message_id or c.block_id}"

        for rank, c in enumerate(lexical_list, start=1):
            k = key_for(c)
            rrf = 1.0 / (RRF_K + rank)
            if k not in by_key:
                c_copy = c.model_copy()
                c_copy.rrf_score = round(rrf, 6)
                c_copy.final_score = round(rrf, 6)
                by_key[k] = c_copy
            else:
                by_key[k].lexical_score = max(by_key[k].lexical_score, c.lexical_score)
                by_key[k].rrf_score = round(by_key[k].rrf_score + rrf, 6)
                by_key[k].final_score = by_key[k].rrf_score
                for r in c.matched_routes:
                    if r not in by_key[k].matched_routes:
                        by_key[k].matched_routes.append(r)

        for rank, c in enumerate(dense_list, start=1):
            k = key_for(c)
            rrf = 1.0 / (RRF_K + rank)
            if k not in by_key:
                c_copy = c.model_copy()
                c_copy.rrf_score = round(rrf, 6)
                c_copy.final_score = round(rrf, 6)
                by_key[k] = c_copy
            else:
                by_key[k].dense_score = max(by_key[k].dense_score, c.dense_score)
                by_key[k].rrf_score = round(by_key[k].rrf_score + rrf, 6)
                by_key[k].final_score = by_key[k].rrf_score
                for r in c.matched_routes:
                    if r not in by_key[k].matched_routes:
                        by_key[k].matched_routes.append(r)

        fused = list(by_key.values())
        fused.sort(key=lambda x: x.rrf_score, reverse=True)
        return fused

    @staticmethod
    def _deduplicate_and_group(candidates: list[RetrievedCandidate]) -> list[RetrievedCandidate]:
        """
        Deduplicates near-identical excerpts (e.g. duplicate pasted messages) and assigns
        discussion_group_id to messages occurring within 30 minutes of each other.
        """
        deduped: list[RetrievedCandidate] = []
        seen_signatures: set[str] = set()

        for c in candidates:
            norm_excerpt = re.sub(r"\s+", " ", c.excerpt.lower().strip())
            sig = f"{c.sender or ''}:{norm_excerpt}"
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)
            deduped.append(c)

        # Group messages chronologically into discussion clusters (<= 30 min apart)
        msg_candidates = [c for c in deduped if c.target_type == "message" and c.occurred_at]
        msg_candidates.sort(key=lambda x: x.occurred_at or "")

        group_idx = 0
        prev_dt: datetime | None = None
        prev_source: str | None = None
        for mc in msg_candidates:
            try:
                cur_dt = datetime.fromisoformat(mc.occurred_at)
            except Exception:
                continue
            if prev_dt is None or mc.source_id != prev_source or (cur_dt - prev_dt).total_seconds() > 1800:
                group_idx += 1
            mc.discussion_group_id = f"thread_{group_idx}"
            prev_dt = cur_dt
            prev_source = mc.source_id

        return deduped

    @staticmethod
    def _selective_rerank(parsed_query: ParsedQuery, candidates: list[RetrievedCandidate]) -> list[RetrievedCandidate]:
        """
        Multi-signal reranker invoked selectively for ambiguous, broad, or decision/timeline queries.
        Combines RRF base score, entity/keyword coverage, quoted-phrase bonus, and temporal preference.
        """
        query_entities = {e.lower() for e in parsed_query.entities}
        # Expand entity tokens with lexical equivalences for Hinglish cross-matching
        expanded_entities = set(query_entities)
        for qe in query_entities:
            for grp in LEXICAL_EQUIVALENCES:
                if qe in grp:
                    expanded_entities.update(grp)

        # Determine max timestamp for temporal recency boost on CURRENT queries
        timestamps = [c.occurred_at for c in candidates if c.occurred_at]
        max_ts = max(timestamps) if timestamps else None
        min_ts = min(timestamps) if timestamps else None

        for c in candidates:
            text_low = c.excerpt.lower()
            text_tokens = set(re.findall(r"[a-zA-Z0-9_]+", text_low))

            # Entity / concept overlap
            overlap = len(expanded_entities.intersection(text_tokens))
            entity_boost = min(0.4, overlap * 0.08)

            # Sender direct match boost
            sender_boost = 0.15 if (c.sender and c.sender in parsed_query.senders) else 0.0

            # Multi-route consensus bonus
            route_bonus = 0.15 if len(c.matched_routes) >= 2 else 0.0

            # Temporal recency tie-breaker for current-state / decision queries
            recency_boost = 0.0
            if parsed_query.temporal_mode == TemporalMode.CURRENT and c.occurred_at and max_ts and min_ts and max_ts != min_ts:
                try:
                    t_cur = datetime.fromisoformat(c.occurred_at).timestamp()
                    t_min = datetime.fromisoformat(min_ts).timestamp()
                    t_max = datetime.fromisoformat(max_ts).timestamp()
                    if t_max > t_min:
                        recency_boost = 0.12 * ((t_cur - t_min) / (t_max - t_min))
                except Exception:
                    pass

            rerank = (c.rrf_score * 10.0) + entity_boost + sender_boost + route_bonus + recency_boost
            c.rerank_score = round(rerank, 4)
            c.final_score = c.rerank_score

        candidates.sort(key=lambda x: x.final_score, reverse=True)
        return candidates

    @staticmethod
    def _attach_evidence_ids(workspace_id: str, candidates: list[RetrievedCandidate]) -> None:
        """
        Ensures every returned candidate has a valid foreign-key backed EvidenceReference ID.
        Reuses existing reference if present, otherwise creates one atomically.
        """
        if not candidates:
            return

        with get_db() as conn:
            cursor = conn.cursor()
            for c in candidates:
                if c.target_type == "message" and c.message_id:
                    cursor.execute(
                        "SELECT id FROM evidence_references WHERE workspace_id = ? AND message_id = ? LIMIT 1",
                        (workspace_id, c.message_id)
                    )
                    row = cursor.fetchone()
                    if row:
                        c.evidence_id = row["id"]
                        continue
                elif c.target_type == "document_block" and c.block_id:
                    cursor.execute(
                        "SELECT id FROM evidence_references WHERE workspace_id = ? AND block_id = ? LIMIT 1",
                        (workspace_id, c.block_id)
                    )
                    row = cursor.fetchone()
                    if row:
                        c.evidence_id = row["id"]
                        continue

        # Create missing evidence references outside read-cursor
        for c in candidates:
            if not c.evidence_id:
                ev = EvidenceRepository.create_evidence(
                    workspace_id,
                    EvidenceReferenceCreate(
                        source_id=c.source_id,
                        message_id=c.message_id,
                        block_id=c.block_id,
                        excerpt=c.excerpt
                    )
                )
                c.evidence_id = ev.id

    @classmethod
    def retrieve(
        cls,
        workspace_id: str,
        question: str,
        source_ids: list[str] | None = None,
        source_type: str | None = None,
        sender_filter: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        top_k: int = 10,
        enable_dense: bool = True,
        enable_rerank: bool = True,
    ) -> RetrievalDebugResponse:
        t_start = time.perf_counter()
        timing = RetrievalStageTiming()
        warnings: list[str] = []
        embedder = get_embedder()

        norm_q = re.sub(r"\s+", " ", question.strip().lower())
        cfg_payload = json.dumps(
            {
                "sids": sorted(source_ids) if source_ids else None,
                "stype": source_type,
                "sender": sender_filter,
                "start": start_date,
                "end": end_date,
                "top_k": top_k,
                "dense": enable_dense,
                "rerank": enable_rerank,
                "emb": f"{embedder.model_name}:{embedder.model_version}",
            },
            sort_keys=True,
        )
        cfg_hash = hashlib.sha256(cfg_payload.encode("utf-8")).hexdigest()[:16]
        cached_resp, data_ver, cache_hit = workspace_cache.get(workspace_id, "retrieval", norm_q, cfg_hash)
        if cache_hit and cached_resp is not None:
            res_copy = cached_resp.model_copy(deep=True)
            hit_ms = round((time.perf_counter() - t_start) * 1000, 3)
            res_copy.timing.total_ms = hit_ms
            telemetry.record_timing("retrieval_total_ms", hit_ms)
            return res_copy

        # 1. Parse Query
        t0 = time.perf_counter()
        parsed = QueryParser.parse(
            workspace_id=workspace_id,
            question=question,
            source_ids=source_ids,
            source_type=source_type,
            explicit_sender=sender_filter,
            explicit_start_date=start_date,
            explicit_end_date=end_date,
        )
        timing.parse_ms = round((time.perf_counter() - t0) * 1000, 3)

        # Graph Traversal placeholder (Phase 4 contract: internal not_yet_available)
        if parsed.intent == QueryIntent.GRAPH_RELATION:
            timing.total_ms = round((time.perf_counter() - t_start) * 1000, 3)
            warnings.append("Graph traversal route is not yet available (Knowledge Graph extraction runs in a later phase).")
            return RetrievalDebugResponse(
                workspace_id=workspace_id,
                parsed_query=parsed,
                route_plan=["graph_traversal"],
                service_status="not_yet_available",
                structured_hits=[],
                candidates=[],
                timing=timing,
                embedding_model=embedder.model_name,
                warnings=warnings
            )

        route_plan: list[str] = []
        structured_hits: list[dict] = []
        lexical_candidates: list[RetrievedCandidate] = []
        dense_candidates: list[RetrievedCandidate] = []

        # 2. Structured Route (SQL)
        if parsed.intent in [QueryIntent.STRUCTURED_STATE, QueryIntent.DECISION_HISTORY, QueryIntent.TIMELINE]:
            route_plan.append("structured_sql")
            t0 = time.perf_counter()
            structured_hits = StructuredRetriever.retrieve(workspace_id, parsed)
            timing.structured_ms = round((time.perf_counter() - t0) * 1000, 3)

        # 3. Lexical Route (SQLite FTS5 / BM25)
        route_plan.append("lexical_fts5")
        t0 = time.perf_counter()
        lexical_candidates = LexicalRetriever.retrieve(workspace_id, parsed, top_k=max(top_k * 2, 20))
        timing.lexical_ms = round((time.perf_counter() - t0) * 1000, 3)

        # 4. Multilingual Dense Route (skipped for exact quoted-phrase lookups or confident structured English state hits)
        structured_fast_path = (
            parsed.intent == QueryIntent.STRUCTURED_STATE
            and parsed.language == "en"
            and not parsed.needs_reranking
            and len(structured_hits) >= 1
            and len(lexical_candidates) >= 2
        )
        if enable_dense and parsed.intent != QueryIntent.LEXICAL_EXACT and not structured_fast_path:
            route_plan.append(f"dense_{embedder.model_name}")
            t0 = time.perf_counter()
            dense_candidates = DenseRetriever.retrieve(workspace_id, parsed, top_k=max(top_k * 2, 20), embedder=embedder)
            timing.dense_ms = round((time.perf_counter() - t0) * 1000, 3)

        # 5. Rank Fusion (RRF) & Deduplication
        t0 = time.perf_counter()
        if dense_candidates:
            route_plan.append("rrf_fusion")
            fused = cls._reciprocal_rank_fusion(lexical_candidates, dense_candidates)
        else:
            fused = lexical_candidates
        deduped = cls._deduplicate_and_group(fused)
        timing.fusion_ms = round((time.perf_counter() - t0) * 1000, 3)

        # 6. Selective Reranking (only when needed & enabled)
        if enable_rerank and parsed.needs_reranking and len(deduped) > 1:
            route_plan.append("selective_rerank")
            t0 = time.perf_counter()
            deduped = cls._selective_rerank(parsed, deduped)
            timing.rerank_ms = round((time.perf_counter() - t0) * 1000, 3)

        final_candidates = deduped[:top_k]

        # 7. Attach foreign-key backed EvidenceReference IDs
        cls._attach_evidence_ids(workspace_id, final_candidates)

        timing.total_ms = round((time.perf_counter() - t_start) * 1000, 3)
        telemetry.record_timing("parse_ms", timing.parse_ms)
        if timing.structured_ms:
            telemetry.record_timing("structured_ms", timing.structured_ms)
        telemetry.record_timing("lexical_ms", timing.lexical_ms)
        if timing.dense_ms:
            telemetry.record_timing("dense_ms", timing.dense_ms)
        telemetry.record_timing("fusion_ms", timing.fusion_ms)
        if timing.rerank_ms:
            telemetry.record_timing("rerank_ms", timing.rerank_ms)
        telemetry.record_timing("retrieval_total_ms", timing.total_ms)

        # 8. Log latency telemetry without raw private message bodies
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO retrieval_logs (
                    id, workspace_id, route_selected, parse_ms, structured_ms,
                    lexical_ms, dense_ms, fusion_ms, rerank_ms, total_ms,
                    candidate_count, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, "+".join(route_plan),
                    timing.parse_ms, timing.structured_ms, timing.lexical_ms,
                    timing.dense_ms, timing.fusion_ms, timing.rerank_ms,
                    timing.total_ms, len(final_candidates),
                    datetime.now(timezone.utc).isoformat()
                )
            )

        resp = RetrievalDebugResponse(
            workspace_id=workspace_id,
            parsed_query=parsed,
            route_plan=route_plan,
            service_status="ok",
            structured_hits=structured_hits,
            candidates=final_candidates,
            timing=timing,
            embedding_model=embedder.model_name,
            warnings=warnings
        )
        workspace_cache.put(workspace_id, data_ver, "retrieval", norm_q, cfg_hash, resp)
        return resp
