import json
import re
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from src.backend.database import get_db
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.repositories.evidence_repo import EvidenceRepository


# General technical vocabulary catalog (domain-agnostic; only recorded when present in workspace text)
TECH_CATALOG: dict[str, str] = {
    "django": "Django",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "react": "React",
    "next.js": "Next.js",
    "nextjs": "Next.js",
    "vue": "Vue",
    "angular": "Angular",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "sqlite": "SQLite",
    "mysql": "MySQL",
    "duckdb": "DuckDB",
    "cockroachdb": "CockroachDB",
    "mongodb": "MongoDB",
    "firebase": "Firebase",
    "redis": "Redis",
    "kafka": "Kafka",
    "rabbitmq": "RabbitMQ",
    "mosquitto": "Mosquitto MQTT",
    "mqtt": "MQTT",
    "razorpay": "Razorpay",
    "stripe": "Stripe",
    "upi": "UPI",
    "render": "Render",
    "railway": "Railway",
    "aws": "AWS",
    "gcp": "GCP",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "graphql": "GraphQL",
    "grpc": "gRPC",
    "oauth": "OAuth",
    "jwt": "JWT",
    "python": "Python",
    "typescript": "TypeScript",
}

API_PATTERNS = [
    re.compile(r"\b([A-Za-z0-9_-]+\s+(?:API|endpoint|contract|webhook))\b", re.IGNORECASE),
    re.compile(r"\b(API\s+contract|REST\s+API|GraphQL\s+API|webhook\s+signature)\b", re.IGNORECASE),
    re.compile(r"(/api/[a-zA-Z0-9_/{}-]+)"),
]

SERVICE_PATTERNS = [
    re.compile(r"\b([A-Za-z0-9_-]+\s+(?:service|gateway|worker|broker|bus|engine|queue))\b", re.IGNORECASE),
]

RISK_MARKERS = {"bill aa jata", "risk", "blocker", "overloaded", "kyc chahiye", "allowed nahi", "warning", "fail", "latency", "outage"}
REQ_MARKERS = {"must ", "chahiye", "required", "requirement", "mandatory", "contract", "need "}

CONFIRMED_TECH_WORDS = {"decided", "final", "confirmed", "locked", "agreed", "pakka", "deploying on", "hosted on", "approved"}
IMPLEMENTED_WORDS = {"done", "merged", "integrated", "chal raha", "ready", "implemented", "built", "live"}
SUPERSEDED_WORDS = {"drop", "dropped", "scrap", "scrapped", "don't use", "no ", "instead of", "replaced", "switched from", "nahi"}
PROPOSED_WORDS = {"i say", "ya ", "option", "suggest", "propose", "proposed", "considered", "evaluating", "could use", "consider", "maybe", "shayad"}


def _infer_arch_status(text: str, tech_token_low: str) -> tuple[str, str, float]:
    """
    Distinguishes implemented / confirmed / superseded / proposed / mentioned technology or component states
    scoped strictly to the clause mentioning `tech_token_low`.
    Returns (status_label, validation_state, confidence).
    """
    if "\n" not in text and len(text) < 120 and not re.search(r"\b(?:while|whereas|but|however)\b", text, re.IGNORECASE):
        clause_text = text
    else:
        clauses = re.split(r"(?:[.;\n]+|,\s*(?:while|whereas|but|however)\s+)", text, flags=re.IGNORECASE)
        matching = [c for c in clauses if re.search(rf"\b{re.escape(tech_token_low)}\b", c.lower())]
        clause_text = " ".join(matching) if matching else text
    low = clause_text.lower()

    # Check explicit rejection / drop / supersession in the matching clause
    if (
        re.search(rf"\b(?:no|drop|scrap|don't use|not)\s+{re.escape(tech_token_low)}\b", low)
        or (f"{tech_token_low} drop" in low)
        or (f"{tech_token_low} scrap" in low)
        or (f"instead of {tech_token_low}" in low)
        or any(sw in low and "final" not in low for sw in ("don't use", "wala scrap"))
    ):
        return "superseded", "confirmed", 0.9

    if any(w in low for w in PROPOSED_WORDS) or "?" in clause_text:
        return "proposed", "proposed", 0.72

    if any(w in low for w in IMPLEMENTED_WORDS) and "nahi" not in low and "pending" not in low:
        return "implemented", "confirmed", 0.92

    if any(w in low for w in CONFIRMED_TECH_WORDS):
        return "confirmed", "confirmed", 0.9

    return "mentioned", "inferred", 0.6


class GraphService:
    @staticmethod
    def has_graph_data(workspace_id: str) -> bool:
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM graph_relations WHERE workspace_id = ?", (workspace_id,))
            return cur.fetchone()[0] > 0

    @staticmethod
    def _ensure_evidence_for_message(workspace_id: str, source_id: str, message_id: str, excerpt: str) -> str:
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id FROM evidence_references WHERE workspace_id = ? AND message_id = ? LIMIT 1",
                (workspace_id, message_id),
            )
            row = cur.fetchone()
            if row:
                return row["id"]
        ev = EvidenceRepository.create_evidence(
            workspace_id,
            EvidenceReferenceCreate(source_id=source_id, message_id=message_id, excerpt=excerpt[:500]),
        )
        return ev.id

    @staticmethod
    def _ensure_evidence_for_block(workspace_id: str, source_id: str, block_id: str, excerpt: str) -> str:
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT id FROM evidence_references WHERE workspace_id = ? AND block_id = ? LIMIT 1",
                (workspace_id, block_id),
            )
            row = cur.fetchone()
            if row:
                return row["id"]
        ev = EvidenceRepository.create_evidence(
            workspace_id,
            EvidenceReferenceCreate(source_id=source_id, block_id=block_id, excerpt=excerpt[:500]),
        )
        return ev.id

    @staticmethod
    def _upsert_graph_entity(
        cursor,
        workspace_id: str,
        canonical_name: str,
        entity_type: str,
        evidence_id: str,
        occurred_at: str,
        now: str,
        status_label: str = "mentioned",
        validation_state: str = "inferred",
        confidence: float = 0.8,
        source_id: str | None = None,
        source_version_id: str | None = None,
        aliases: list[str] | None = None,
        description: str | None = None,
    ) -> str:
        """
        Cautious entity upsert:
        - NEVER merges two People solely because names share similarity/prefix.
        - Respects merged_into_entity_id forwarding only when user-reviewed merge occurred.
        """
        clean_name = canonical_name.strip()
        cursor.execute(
            """
            SELECT id, status_label, validation_state, is_user_confirmed, merged_into_entity_id, aliases_json
            FROM entities
            WHERE workspace_id = ? AND LOWER(canonical_name) = LOWER(?) AND entity_type = ?
            LIMIT 1
            """,
            (workspace_id, clean_name, entity_type),
        )
        row = cursor.fetchone()
        rank = {"mentioned": 1, "proposed": 2, "superseded": 3, "confirmed": 4, "implemented": 5}

        if row:
            target_id = row["merged_into_entity_id"] or row["id"]
            if not row["is_user_confirmed"]:
                cur_rank = rank.get(row["status_label"], 1)
                new_rank = rank.get(status_label, 1)
                if new_rank >= cur_rank:
                    cursor.execute(
                        """
                        UPDATE entities
                        SET status_label = ?, validation_state = ?, confidence = MAX(confidence, ?),
                            description = COALESCE(?, description)
                        WHERE id = ?
                        """,
                        (status_label, validation_state, confidence, description, target_id),
                    )
            if aliases:
                existing_al = set(json.loads(row["aliases_json"] or "[]"))
                existing_al.update(a for a in aliases if a.lower() != clean_name.lower())
                cursor.execute("UPDATE entities SET aliases_json = ? WHERE id = ?", (json.dumps(sorted(existing_al)), target_id))
            ent_id = target_id
        else:
            ent_id = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO entities (
                    id, workspace_id, canonical_name, entity_type, aliases_json,
                    extraction_method, confidence, validation_state, status_label,
                    description, source_id, source_version_id, occurred_at, recorded_at
                ) VALUES (?, ?, ?, ?, ?, 'rule_deterministic', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ent_id, workspace_id, clean_name, entity_type,
                    json.dumps(aliases or []), confidence, validation_state, status_label,
                    description, source_id, source_version_id, occurred_at, now,
                ),
            )

        cursor.execute(
            """
            INSERT INTO entity_mentions (id, workspace_id, entity_id, evidence_id, mention_text, occurred_at, recorded_at)
            SELECT ?, ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM entity_mentions WHERE workspace_id = ? AND entity_id = ? AND evidence_id = ?
            )
            """,
            (str(uuid.uuid4()), workspace_id, ent_id, evidence_id, clean_name, occurred_at, now, workspace_id, ent_id, evidence_id),
        )
        return ent_id

    @staticmethod
    def _upsert_relation(
        cursor,
        workspace_id: str,
        subject_id: str,
        predicate: str,
        object_id: str,
        evidence_id: str,
        source_id: str,
        occurred_at: str,
        now: str,
        validation_state: str = "inferred",
        confidence: float = 0.8,
        rationale: str | None = None,
        source_version_id: str | None = None,
    ) -> str:
        if subject_id == object_id:
            return ""
        cursor.execute(
            """
            SELECT id, validation_state FROM graph_relations
            WHERE workspace_id = ? AND subject_entity_id = ? AND predicate = ? AND object_entity_id = ?
            LIMIT 1
            """,
            (workspace_id, subject_id, predicate, object_id),
        )
        existing = cursor.fetchone()
        if existing:
            if validation_state == "confirmed" and existing["validation_state"] != "confirmed":
                cursor.execute(
                    """
                    UPDATE graph_relations
                    SET validation_state = 'confirmed', confidence = MAX(confidence, ?),
                        evidence_id = ?, occurred_at = ?, rationale = COALESCE(?, rationale)
                    WHERE id = ?
                    """,
                    (confidence, evidence_id, occurred_at, rationale, existing["id"]),
                )
            return existing["id"]

        rel_id = str(uuid.uuid4())
        cursor.execute(
            """
            INSERT INTO graph_relations (
                id, workspace_id, subject_entity_id, predicate, object_entity_id,
                occurred_at, recorded_at, valid_from, extraction_method, confidence,
                validation_state, source_id, source_version_id, evidence_id, rationale
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'rule_deterministic', ?, ?, ?, ?, ?, ?)
            """,
            (
                rel_id, workspace_id, subject_id, predicate, object_id,
                occurred_at, now, occurred_at, confidence, validation_state,
                source_id, source_version_id, evidence_id, rationale,
            ),
        )
        return rel_id

    @classmethod
    def extract_workspace_graph(cls, workspace_id: str, force: bool = False) -> dict[str, Any]:
        """
        Builds a persisted relational knowledge graph & technical architecture model from
        canonical entities, tasks, decisions, milestones, messages, and documents.
        Every node and edge carries explicit provenance and epistemic validation status.
        """
        now = datetime.now(timezone.utc).isoformat()

        with get_db() as conn:
            cursor = conn.cursor()
            if not force:
                cursor.execute("SELECT COUNT(*) FROM graph_relations WHERE workspace_id = ?", (workspace_id,))
                if cursor.fetchone()[0] > 0:
                    return cls.get_architecture_overview(workspace_id)

            # Fetch workspace canonical records
            cursor.execute(
                "SELECT id, filename, file_type, version, current_version_id, interpretation_status FROM sources WHERE workspace_id = ?",
                (workspace_id,),
            )
            sources = [dict(r) for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT m.*, s.filename AS source_filename, s.version AS source_version
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                WHERE m.workspace_id = ? AND m.is_deleted = 0 AND m.message_type != 'reaction'
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                ORDER BY m.occurred_at ASC, m.line_start ASC
                """,
                (workspace_id,),
            )
            messages = [dict(r) for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT b.*, s.filename AS source_filename, s.version AS source_version
                FROM document_blocks b
                JOIN sources s ON s.id = b.source_id
                WHERE b.workspace_id = ?
                  AND s.interpretation_status = 'interpreted'
                  AND (s.current_version_id IS NULL OR b.source_version_id = s.current_version_id)
                """,
                (workspace_id,),
            )
            doc_blocks = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT * FROM tasks WHERE workspace_id = ?", (workspace_id,))
            tasks = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT * FROM decisions WHERE workspace_id = ?", (workspace_id,))
            decisions = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT * FROM milestones WHERE workspace_id = ?", (workspace_id,))
            milestones = [dict(r) for r in cursor.fetchall()]

        # Ensure evidence references exist cleanly outside long write tx
        msg_ev_map: dict[str, str] = {}
        for m in messages:
            msg_ev_map[m["id"]] = cls._ensure_evidence_for_message(workspace_id, m["source_id"], m["id"], m["content"])

        blk_ev_map: dict[str, str] = {}
        for b in doc_blocks:
            blk_ev_map[b["id"]] = cls._ensure_evidence_for_block(workspace_id, b["source_id"], b["id"], b["content"])

        doc_entity_map: dict[str, str] = {}
        module_entities: dict[str, str] = {}
        tech_entities: dict[str, str] = {}
        person_entities: dict[str, str] = {}
        decision_entities: dict[str, str] = {}

        with get_db() as conn:
            cursor = conn.cursor()

            # 1. Documents as Document entities
            for src in sources:
                if src["file_type"] == "whatsapp":
                    continue
                first_blk = next((b for b in doc_blocks if b["source_id"] == src["id"]), None)
                if not first_blk:
                    continue
                ev_id = blk_ev_map[first_blk["id"]]
                doc_eid = cls._upsert_graph_entity(
                    cursor, workspace_id, src["filename"], "Document", ev_id,
                    first_blk["recorded_at"], now, status_label="confirmed", validation_state="confirmed",
                    confidence=1.0, source_id=src["id"], source_version_id=src["current_version_id"],
                )
                doc_entity_map[src["id"]] = doc_eid

            # 2. Team & People (strict exact-name Person entities, never fuzzy merged)
            cursor.execute("SELECT name FROM workspaces WHERE id = ?", (workspace_id,))
            ws_row = cursor.fetchone()
            team_ev = next(iter(msg_ev_map.values()), next(iter(blk_ev_map.values()), None))
            team_src = sources[0]["id"] if sources else None
            team_eid = None
            if ws_row and team_ev and team_src:
                team_eid = cls._upsert_graph_entity(
                    cursor, workspace_id, ws_row["name"], "Team", team_ev, now, now,
                    status_label="confirmed", validation_state="confirmed", confidence=1.0, source_id=team_src,
                )

            for m in messages:
                if m["sender"] and m["id"] in msg_ev_map:
                    ev_id = msg_ev_map[m["id"]]
                    peid = cls._upsert_graph_entity(
                        cursor, workspace_id, m["sender"], "Person", ev_id,
                        m["occurred_at"] or now, now, status_label="confirmed", validation_state="confirmed",
                        confidence=1.0, source_id=m["source_id"], source_version_id=m["source_version_id"],
                    )
                    person_entities[m["sender"].lower()] = peid
                    if team_eid:
                        cls._upsert_relation(
                            cursor, workspace_id, peid, "discussed_with", team_eid,
                            ev_id, m["source_id"], m["occurred_at"] or now, now,
                            validation_state="confirmed", confidence=1.0, rationale="Workspace participant",
                        )

            # 3. Tasks & ProjectModules
            for t in tasks:
                cursor.execute(
                    "SELECT evidence_id FROM task_evidence_links WHERE task_id = ? AND workspace_id = ? LIMIT 1",
                    (t["id"], workspace_id),
                )
                ev_r = cursor.fetchone()
                if not ev_r:
                    continue
                ev_id = ev_r["evidence_id"]
                cursor.execute("SELECT source_id FROM evidence_references WHERE id = ?", (ev_id,))
                src_r = cursor.fetchone()
                src_id = src_r["source_id"] if src_r else (sources[0]["id"] if sources else "")
                st_label = "implemented" if t["current_status"] == "completed" else (
                    "confirmed" if t["current_status"] in ("assigned", "in_progress") else "proposed"
                )
                val_st = "confirmed" if t["is_user_confirmed"] or t["current_status"] in ("completed", "assigned", "in_progress") else "proposed"
                t_eid = cls._upsert_graph_entity(
                    cursor, workspace_id, t["title"], "Task", ev_id, t["occurred_at"], now,
                    status_label=st_label, validation_state=val_st, confidence=t["confidence"], source_id=src_id,
                )
                mod_eid = cls._upsert_graph_entity(
                    cursor, workspace_id, t["title"], "ProjectModule", ev_id, t["occurred_at"], now,
                    status_label=st_label, validation_state=val_st, confidence=t["confidence"], source_id=src_id,
                )
                module_entities[t["normalized_title"]] = mod_eid
                cls._upsert_relation(
                    cursor, workspace_id, t_eid, "implemented_in", mod_eid,
                    ev_id, src_id, t["occurred_at"], now, validation_state=val_st, confidence=0.9,
                    rationale=f"Task '{t['title']}' maps to module '{t['title']}'",
                )
                if t["current_owner_name"] and t["current_owner_name"].lower() in person_entities:
                    peid = person_entities[t["current_owner_name"].lower()]
                    cls._upsert_relation(
                        cursor, workspace_id, t_eid, "assigned_to", peid,
                        ev_id, src_id, t["occurred_at"], now, validation_state=val_st, confidence=0.9,
                        rationale=f"Current task owner: {t['current_owner_name']}",
                    )
                    cls._upsert_relation(
                        cursor, workspace_id, peid, "owns_module", mod_eid,
                        ev_id, src_id, t["occurred_at"], now, validation_state=val_st, confidence=0.88,
                        rationale=f"{t['current_owner_name']} owns module '{t['title']}'",
                    )

            # 4. Decisions & Milestones & Supersedes & Affects
            for d in decisions:
                cursor.execute(
                    "SELECT evidence_id FROM decision_evidence_links WHERE decision_id = ? AND workspace_id = ? LIMIT 1",
                    (d["id"], workspace_id),
                )
                ev_r = cursor.fetchone()
                if not ev_r:
                    continue
                ev_id = ev_r["evidence_id"]
                cursor.execute("SELECT source_id FROM evidence_references WHERE id = ?", (ev_id,))
                src_r = cursor.fetchone()
                src_id = src_r["source_id"] if src_r else (sources[0]["id"] if sources else "")
                st_label = "superseded" if d["current_status"] == "superseded" else (
                    "confirmed" if d["current_status"] == "confirmed" else "proposed"
                )
                val_st = "confirmed" if d["current_status"] in ("confirmed", "superseded") else "proposed"
                dec_title = f"{d['topic']}: {d['current_decision_text'][:60]}"
                deid = cls._upsert_graph_entity(
                    cursor, workspace_id, dec_title, "Decision", ev_id, d["occurred_at"], now,
                    status_label=st_label, validation_state=val_st, confidence=d["confidence"],
                    source_id=src_id, description=d["current_decision_text"],
                )
                decision_entities[d["id"]] = deid

                if d["proposed_by"] and d["proposed_by"].lower() in person_entities:
                    cls._upsert_relation(
                        cursor, workspace_id, deid, "decided_by", person_entities[d["proposed_by"].lower()],
                        ev_id, src_id, d["occurred_at"], now, validation_state=val_st, confidence=0.9,
                        rationale=f"Decision recorded by {d['proposed_by']}",
                    )

                # Connect decision -> affected modules/topics
                dec_low = f"{d['topic']} {d['current_decision_text']}".lower()
                topic_eid = cls._upsert_graph_entity(
                    cursor, workspace_id, d["topic"].replace("_", " "), "Topic", ev_id,
                    d["occurred_at"], now, status_label=st_label, validation_state=val_st, confidence=0.85, source_id=src_id,
                )
                cls._upsert_relation(
                    cursor, workspace_id, deid, "affects", topic_eid,
                    ev_id, src_id, d["occurred_at"], now, validation_state=val_st, confidence=0.88,
                    rationale=f"Decision targets topic '{d['topic']}'",
                )
                for norm_mod, meid in module_entities.items():
                    mod_words = [w for w in re.findall(r"[a-z0-9]+", norm_mod) if len(w) >= 3]
                    if any(w in dec_low for w in mod_words) or ("payment" in d["topic"] and "payment" in norm_mod) or ("hosting" in d["topic"] and "deploy" in norm_mod):
                        cls._upsert_relation(
                            cursor, workspace_id, deid, "affects", meid,
                            ev_id, src_id, d["occurred_at"], now, validation_state=val_st, confidence=0.88,
                            rationale=f"Decision '{dec_title}' affects module '{norm_mod}'",
                        )

            for d in decisions:
                if d.get("superseded_by_decision_id") and d["id"] in decision_entities and d["superseded_by_decision_id"] in decision_entities:
                    cursor.execute(
                        "SELECT evidence_id FROM decision_evidence_links WHERE decision_id = ? LIMIT 1",
                        (d["superseded_by_decision_id"],),
                    )
                    ev_r = cursor.fetchone()
                    ev_id = ev_r["evidence_id"] if ev_r else next(iter(msg_ev_map.values()), "")
                    src_id = sources[0]["id"] if sources else ""
                    if ev_id:
                        cls._upsert_relation(
                            cursor, workspace_id,
                            decision_entities[d["superseded_by_decision_id"]],
                            "supersedes",
                            decision_entities[d["id"]],
                            ev_id, src_id, d["occurred_at"], now,
                            validation_state="confirmed", confidence=0.95,
                            rationale="Later decision explicitly superseded earlier decision.",
                        )

            for ms in milestones:
                cls._upsert_graph_entity(
                    cursor, workspace_id, ms["title"], "Milestone", ms["evidence_id"],
                    ms["occurred_at"], now, status_label="confirmed" if ms["status"] == "confirmed" else "proposed",
                    validation_state=ms["validation_state"], confidence=ms["confidence"], source_id=ms["source_id"],
                    description=ms["target_date_raw"],
                )

            # 5. Technical Architecture Extraction from both Messages & Interpreted Document Blocks
            corpus_items: list[dict] = []
            for m in messages:
                corpus_items.append({
                    "kind": "message",
                    "id": m["id"],
                    "source_id": m["source_id"],
                    "source_version_id": m["source_version_id"],
                    "occurred_at": m["occurred_at"] or now,
                    "sender": m["sender"],
                    "text": m["content"],
                    "evidence_id": msg_ev_map[m["id"]],
                })
            for b in doc_blocks:
                corpus_items.append({
                    "kind": "document_block",
                    "id": b["id"],
                    "source_id": b["source_id"],
                    "source_version_id": b["source_version_id"],
                    "occurred_at": b["recorded_at"] or now,
                    "sender": None,
                    "text": f"{b.get('heading') or ''} {b['content']}".strip(),
                    "evidence_id": blk_ev_map[b["id"]],
                })

            for item in corpus_items:
                txt = item["text"]
                low = txt.lower()
                ev_id = item["evidence_id"]
                src_id = item["source_id"]
                ts = item["occurred_at"]
                doc_eid = doc_entity_map.get(src_id)

                # Extract Technology entities & status (proposed vs confirmed vs implemented vs superseded)
                found_techs_in_item: list[tuple[str, str, str]] = []
                for tech_key, tech_canon in TECH_CATALOG.items():
                    if re.search(rf"\b{re.escape(tech_key)}\b", low):
                        st_label, val_st, conf = _infer_arch_status(txt, tech_key)
                        teid = cls._upsert_graph_entity(
                            cursor, workspace_id, tech_canon, "Technology", ev_id, ts, now,
                            status_label=st_label, validation_state=val_st, confidence=conf,
                            source_id=src_id, source_version_id=item["source_version_id"],
                            aliases=[tech_key] if tech_key != tech_canon.lower() else [],
                        )
                        tech_entities[tech_canon.lower()] = teid
                        found_techs_in_item.append((tech_canon, teid, val_st))

                        if doc_eid:
                            cls._upsert_relation(
                                cursor, workspace_id, teid, "mentioned_in", doc_eid,
                                ev_id, src_id, ts, now, validation_state="confirmed", confidence=0.95,
                                rationale=f"Technology '{tech_canon}' referenced in document",
                            )
                        elif item["sender"] and item["sender"].lower() in person_entities:
                            cls._upsert_relation(
                                cursor, workspace_id, person_entities[item["sender"].lower()], "discussed_with", teid,
                                ev_id, src_id, ts, now, validation_state=val_st, confidence=conf,
                                rationale=f"{item['sender']} discussed '{tech_canon}' ({st_label})",
                            )

                        # Connect matching modules -> uses_technology
                        for norm_mod, meid in module_entities.items():
                            mod_words = [w for w in re.findall(r"[a-z0-9]+", norm_mod) if len(w) >= 3]
                            if any(w in low for w in mod_words) and st_label != "superseded":
                                cls._upsert_relation(
                                    cursor, workspace_id, meid, "uses_technology", teid,
                                    ev_id, src_id, ts, now, validation_state=val_st, confidence=conf,
                                    rationale=f"Module '{norm_mod}' uses/targets '{tech_canon}' ({st_label})",
                                )

                # Extract API / Interface entities
                for pat in API_PATTERNS:
                    for m_api in pat.findall(txt):
                        api_name = m_api.strip()
                        if len(api_name) < 4:
                            continue
                        aeid = cls._upsert_graph_entity(
                            cursor, workspace_id, api_name, "API", ev_id, ts, now,
                            status_label="confirmed" if "ready" in low or "merged" in low else "mentioned",
                            validation_state="inferred", confidence=0.8, source_id=src_id,
                        )
                        if doc_eid:
                            cls._upsert_relation(
                                cursor, workspace_id, aeid, "documented_by", doc_eid,
                                ev_id, src_id, ts, now, validation_state="confirmed", confidence=0.95,
                                rationale=f"API/interface '{api_name}' documented in source",
                            )
                        for norm_mod, meid in module_entities.items():
                            if any(w in low for w in re.findall(r"[a-z0-9]+", norm_mod) if len(w) >= 3):
                                cls._upsert_relation(
                                    cursor, workspace_id, meid, "depends_on", aeid,
                                    ev_id, src_id, ts, now, validation_state="inferred", confidence=0.78,
                                    rationale=f"'{norm_mod}' references '{api_name}'",
                                )

                # Extract Service components
                for pat in SERVICE_PATTERNS:
                    for m_svc in pat.findall(txt):
                        svc_name = m_svc.strip()
                        if len(svc_name) < 5 or svc_name.lower().startswith("customer "):
                            continue
                        st_label, val_st, conf = _infer_arch_status(txt, svc_name.lower())
                        seid = cls._upsert_graph_entity(
                            cursor, workspace_id, svc_name, "Service", ev_id, ts, now,
                            status_label=st_label, validation_state=val_st, confidence=conf, source_id=src_id,
                        )
                        if doc_eid:
                            cls._upsert_relation(
                                cursor, workspace_id, seid, "documented_by", doc_eid,
                                ev_id, src_id, ts, now, validation_state="confirmed", confidence=0.9,
                                rationale=f"Service '{svc_name}' documented in source",
                            )

                # Explicit dependency statements ("depends on", "requires", "uses", "blocked by")
                if any(dp in low for dp in ("depends on", "depend on", "requires", "stored in", "schema")):
                    matched_mods = [
                        (nm, mid) for nm, mid in module_entities.items()
                        if any(w in low for w in re.findall(r"[a-z0-9]+", nm) if len(w) >= 4)
                    ]
                    if len(matched_mods) >= 2:
                        cls._upsert_relation(
                            cursor, workspace_id, matched_mods[0][1], "depends_on", matched_mods[1][1],
                            ev_id, src_id, ts, now, validation_state="inferred", confidence=0.76,
                            rationale=f"Co-referenced dependency/schema statement: '{txt[:90]}'",
                        )
                    for nm, mid in matched_mods:
                        for _, teid, val_st in found_techs_in_item:
                            cls._upsert_relation(
                                cursor, workspace_id, mid, "depends_on", teid,
                                ev_id, src_id, ts, now, validation_state=val_st, confidence=0.84,
                                rationale=f"Dependency on technology expressed in '{txt[:90]}'",
                            )

                # Extract Risks & Requirements
                if any(rm in low for rm in RISK_MARKERS):
                    cls._upsert_graph_entity(
                        cursor, workspace_id, txt[:70], "Risk", ev_id, ts, now,
                        status_label="confirmed", validation_state="inferred", confidence=0.78,
                        source_id=src_id, description=txt,
                    )
                if any(rq in low for rq in REQ_MARKERS):
                    reid = cls._upsert_graph_entity(
                        cursor, workspace_id, txt[:70], "Requirement", ev_id, ts, now,
                        status_label="confirmed", validation_state="confirmed", confidence=0.84,
                        source_id=src_id, description=txt,
                    )
                    if doc_eid:
                        cls._upsert_relation(
                            cursor, workspace_id, reid, "documented_by", doc_eid,
                            ev_id, src_id, ts, now, validation_state="confirmed", confidence=0.9,
                            rationale="Requirement recorded in document",
                        )

        return cls.get_architecture_overview(workspace_id)

    @staticmethod
    def _find_person_merge_candidates(entities: list[dict]) -> list[dict]:
        """Surfaces similar Person names as REVIEW-ONLY candidates; never auto-merges."""
        people = [e for e in entities if e["entity_type"] == "Person" and not e.get("merged_into_entity_id")]
        candidates = []
        for i, p1 in enumerate(people):
            n1 = p1["canonical_name"].lower().strip()
            for p2 in people[i + 1:]:
                n2 = p2["canonical_name"].lower().strip()
                t1 = n1.split()[0]
                t2 = n2.split()[0]
                if t1 == t2 or n1 in n2 or n2 in n1:
                    candidates.append({
                        "entity_a": {"id": p1["id"], "name": p1["canonical_name"]},
                        "entity_b": {"id": p2["id"], "name": p2["canonical_name"]},
                        "reason": "Shared first name or prefix — kept separate unless user explicitly merges.",
                    })
        return candidates

    @classmethod
    def get_architecture_overview(
        cls,
        workspace_id: str,
        entity_type: str | None = None,
        validation_state: str | None = None,
        status_label: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        with get_db() as conn:
            cursor = conn.cursor()
            clauses = ["workspace_id = ?", "merged_into_entity_id IS NULL"]
            params: list[Any] = [workspace_id]
            if entity_type:
                clauses.append("entity_type = ?")
                params.append(entity_type)
            if validation_state:
                clauses.append("validation_state = ?")
                params.append(validation_state)
            if status_label:
                clauses.append("status_label = ?")
                params.append(status_label)
            if search:
                clauses.append("LOWER(canonical_name) LIKE ?")
                params.append(f"%{search.lower()}%")

            cursor.execute(
                f"SELECT * FROM entities WHERE {' AND '.join(clauses)} ORDER BY confidence DESC, canonical_name ASC",
                params,
            )
            entities = [dict(r) for r in cursor.fetchall()]

            cursor.execute(
                """
                SELECT gr.*, es.canonical_name AS subject_name, es.entity_type AS subject_type,
                       eo.canonical_name AS object_name, eo.entity_type AS object_type
                FROM graph_relations gr
                JOIN entities es ON es.id = gr.subject_entity_id
                JOIN entities eo ON eo.id = gr.object_entity_id
                WHERE gr.workspace_id = ?
                  AND es.merged_into_entity_id IS NULL
                  AND eo.merged_into_entity_id IS NULL
                ORDER BY gr.confidence DESC, gr.occurred_at DESC
                """,
                (workspace_id,),
            )
            relations = [dict(r) for r in cursor.fetchall()]

            # Also collect all active entities unfiltered for accurate merge-candidate detection
            cursor.execute(
                "SELECT * FROM entities WHERE workspace_id = ? AND merged_into_entity_id IS NULL",
                (workspace_id,),
            )
            all_active_entities = [dict(r) for r in cursor.fetchall()]

        return {
            "workspace_id": workspace_id,
            "entities": entities,
            "relations": relations,
            "merge_candidates": cls._find_person_merge_candidates(all_active_entities),
            "counts": {
                "total_entities": len(all_active_entities),
                "total_relations": len(relations),
                "confirmed_entities": sum(1 for e in all_active_entities if e["validation_state"] in ("confirmed", "user_confirmed")),
                "proposed_or_inferred_entities": sum(1 for e in all_active_entities if e["validation_state"] in ("proposed", "inferred")),
                "technologies_confirmed": sum(1 for e in all_active_entities if e["entity_type"] == "Technology" and e["status_label"] in ("confirmed", "implemented")),
                "technologies_proposed": sum(1 for e in all_active_entities if e["entity_type"] == "Technology" and e["status_label"] == "proposed"),
            },
        }

    @staticmethod
    def traverse_entity(
        workspace_id: str,
        entity_id: str,
        max_depth: int = 2,
        limit: int = 60,
    ) -> dict[str, Any]:
        """Bounded, cycle-safe BFS traversal starting at `entity_id` within `workspace_id`."""
        bounded_depth = max(1, min(4, max_depth))
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM entities WHERE id = ? AND workspace_id = ?",
                (entity_id, workspace_id),
            )
            root = cursor.fetchone()
            if not root:
                raise ValueError(f"Entity '{entity_id}' not found in workspace '{workspace_id}'.")

            visited_nodes: dict[str, dict] = {root["id"]: dict(root)}
            collected_edges: dict[str, dict] = {}
            queue: deque[tuple[str, int]] = deque([(root["id"], 0)])

            while queue and len(visited_nodes) < limit:
                cur_id, depth = queue.popleft()
                if depth >= bounded_depth:
                    continue

                cursor.execute(
                    """
                    SELECT gr.*, es.canonical_name AS subject_name, es.entity_type AS subject_type,
                           eo.canonical_name AS object_name, eo.entity_type AS object_type
                    FROM graph_relations gr
                    JOIN entities es ON es.id = gr.subject_entity_id
                    JOIN entities eo ON eo.id = gr.object_entity_id
                    WHERE gr.workspace_id = ?
                      AND (gr.subject_entity_id = ? OR gr.object_entity_id = ?)
                      AND es.merged_into_entity_id IS NULL
                      AND eo.merged_into_entity_id IS NULL
                    LIMIT ?
                    """,
                    (workspace_id, cur_id, cur_id, limit),
                )
                for edge in cursor.fetchall():
                    collected_edges[edge["id"]] = dict(edge)
                    nbr_id = edge["object_entity_id"] if edge["subject_entity_id"] == cur_id else edge["subject_entity_id"]
                    if nbr_id not in visited_nodes:
                        cursor.execute("SELECT * FROM entities WHERE id = ? AND workspace_id = ?", (nbr_id, workspace_id))
                        nbr = cursor.fetchone()
                        if nbr:
                            visited_nodes[nbr_id] = dict(nbr)
                            queue.append((nbr_id, depth + 1))

            # Collect direct mentions + resolve citations for every returned edge
            cursor.execute(
                "SELECT evidence_id FROM entity_mentions WHERE workspace_id = ? AND entity_id = ?",
                (workspace_id, root["id"]),
            )
            mention_eids = [r["evidence_id"] for r in cursor.fetchall()]

        edges_out = []
        for edge in collected_edges.values():
            cit = EvidenceRepository.resolve_citation(workspace_id, edge["evidence_id"])
            edge["citation"] = cit.model_dump() if cit else None
            edges_out.append(edge)

        mention_cits = [
            cit.model_dump()
            for eid in mention_eids[:10]
            if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
        ]

        return {
            "workspace_id": workspace_id,
            "root": dict(root),
            "max_depth_applied": bounded_depth,
            "nodes": list(visited_nodes.values()),
            "edges": edges_out,
            "mentions": mention_cits,
        }

    @staticmethod
    def merge_entities(
        workspace_id: str,
        keep_entity_id: str,
        merge_entity_id: str,
        reason: str = "",
        actor: str = "user",
    ) -> dict[str, Any]:
        """Audited user-reviewed entity merge (keeps provenance and supports split/unmerge)."""
        if keep_entity_id == merge_entity_id:
            raise ValueError("Cannot merge an entity into itself.")
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM entities WHERE id = ? AND workspace_id = ?", (keep_entity_id, workspace_id))
            keep_row = cursor.fetchone()
            cursor.execute("SELECT * FROM entities WHERE id = ? AND workspace_id = ?", (merge_entity_id, workspace_id))
            merge_row = cursor.fetchone()
            if not keep_row or not merge_row:
                raise ValueError("One or both entities do not exist in this workspace.")

            aliases = set(json.loads(keep_row["aliases_json"] or "[]"))
            aliases.add(merge_row["canonical_name"])
            aliases.update(json.loads(merge_row["aliases_json"] or "[]"))

            cursor.execute(
                "UPDATE entities SET aliases_json = ?, is_user_confirmed = 1 WHERE id = ?",
                (json.dumps(sorted(aliases)), keep_entity_id),
            )
            cursor.execute(
                "UPDATE entities SET merged_into_entity_id = ? WHERE id = ?",
                (keep_entity_id, merge_entity_id),
            )
            cursor.execute(
                "UPDATE graph_relations SET subject_entity_id = ?, is_user_confirmed = 1 WHERE subject_entity_id = ? AND workspace_id = ?",
                (keep_entity_id, merge_entity_id, workspace_id),
            )
            cursor.execute(
                "UPDATE graph_relations SET object_entity_id = ?, is_user_confirmed = 1 WHERE object_entity_id = ? AND workspace_id = ?",
                (keep_entity_id, merge_entity_id, workspace_id),
            )
            cursor.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'ENTITY_MERGED', 'entity', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, keep_entity_id,
                    json.dumps({"merged_entity": dict(merge_row)}),
                    json.dumps({"kept_entity": keep_entity_id, "added_alias": merge_row["canonical_name"]}),
                    reason or f"Merged '{merge_row['canonical_name']}' into '{keep_row['canonical_name']}'",
                    now,
                ),
            )
        return {"kept_entity_id": keep_entity_id, "merged_entity_id": merge_entity_id, "aliases": sorted(aliases)}

    @staticmethod
    def split_entity(
        workspace_id: str,
        merged_entity_id: str,
        reason: str = "",
        actor: str = "user",
    ) -> dict[str, Any]:
        """Restores a previously merged entity cleanly and logs an AuditEvent."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM entities WHERE id = ? AND workspace_id = ?", (merged_entity_id, workspace_id))
            row = cursor.fetchone()
            if not row or not row["merged_into_entity_id"]:
                raise ValueError("Entity is not currently merged.")
            prev_parent = row["merged_into_entity_id"]
            cursor.execute("UPDATE entities SET merged_into_entity_id = NULL WHERE id = ?", (merged_entity_id,))
            cursor.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'ENTITY_SPLIT', 'entity', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, merged_entity_id,
                    json.dumps({"merged_into_entity_id": prev_parent}),
                    json.dumps({"restored": True}),
                    reason or f"Split/unmerged '{row['canonical_name']}' from parent '{prev_parent}'",
                    now,
                ),
            )
        return {"restored_entity_id": merged_entity_id, "canonical_name": row["canonical_name"]}

    @classmethod
    def query_graph_for_question(cls, workspace_id: str, question: str) -> list[str]:
        """
        Matches relational/architecture questions to persisted graph_relations and
        returns exact verified EvidenceReference IDs (no unsupported facts).
        """
        cls.extract_workspace_graph(workspace_id, force=False)
        low = question.lower()
        toks = {t for t in re.findall(r"[a-zA-Z0-9_/-]+", low) if len(t) >= 3}

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT gr.evidence_id, gr.predicate, gr.rationale, gr.validation_state,
                       es.canonical_name AS subj_name, es.entity_type AS subj_type, es.status_label AS subj_status,
                       eo.canonical_name AS obj_name, eo.entity_type AS obj_type, eo.status_label AS obj_status
                FROM graph_relations gr
                JOIN entities es ON es.id = gr.subject_entity_id
                JOIN entities eo ON eo.id = gr.object_entity_id
                WHERE gr.workspace_id = ?
                  AND es.merged_into_entity_id IS NULL
                  AND eo.merged_into_entity_id IS NULL
                ORDER BY gr.confidence DESC
                """,
                (workspace_id,),
            )
            rows = cursor.fetchall()

        scored: list[tuple[int, str]] = []
        for r in rows:
            blob = f"{r['subj_name']} {r['obj_name']} {r['predicate']} {r['rationale'] or ''} {r['subj_type']} {r['obj_type']}".lower()
            blob_toks = set(re.findall(r"[a-zA-Z0-9_/-]+", blob))
            overlap = len(toks.intersection(blob_toks))
            # Boost specific relational intents
            if ("decision" in low or "decisions" in low or "affected" in low) and r["predicate"] in ("affects", "supersedes", "decided_by"):
                overlap += 2
            if ("depend" in low or "depends" in low or "schema" in low) and r["predicate"] in ("depends_on", "uses_technology", "blocks"):
                overlap += 2
            if ("document" in low or "documents" in low or "contract" in low) and r["predicate"] in ("documented_by", "mentioned_in"):
                overlap += 2
            if any(k in low for k in ("proposed", "confirmed", "technology", "technologies", "tech", "stack", "use", "uses")) and (r["subj_type"] == "Technology" or r["obj_type"] == "Technology"):
                overlap += 2
            if overlap >= 2 and r["evidence_id"]:
                scored.append((overlap, r["evidence_id"]))

        scored.sort(key=lambda x: x[0], reverse=True)
        return list(dict.fromkeys(eid for _, eid in scored[:8]))
