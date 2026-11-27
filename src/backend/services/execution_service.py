import json
import re
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from src.backend.database import get_db
from src.backend.models.canonical import TaskEventCreate
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.extraction_service import ExtractionService, MONTH_MAP

SCHEMA_VERSION = "1.0"

MONTH_PATTERN = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

MILESTONE_KEYWORDS = {
    "milestone", "demo", "demo day", "release", "launch", "beta", "alpha",
    "deadline", "submission", "report", "ppt", "deployment", "deploy",
    "freeze", "cutover", "audit", "go-live", "go live",
}

MILESTONE_COMPLETION_WORDS = {
    "completed", "done", "shipped", "submitted", "finished", "live now", "launched", "passed",
}
MILESTONE_RISK_WORDS = {"at risk", "risk", "delayed", "delay", "late chal", "slip", "behind schedule"}
MILESTONE_BLOCKED_WORDS = {"blocked", "stuck", "halted", "cannot proceed"}

MODULE_HINTS: dict[str, tuple[str, ...]] = {
    "auth": ("auth", "login", "signup", "oauth", "jwt", "session"),
    "payments": ("payment", "payments", "razorpay", "stripe", "upi", "checkout", "webhook", "billing"),
    "database": ("schema", "db", "database", "postgres", "postgresql", "sqlite", "migration", "orders table"),
    "deployment": ("deploy", "deployment", "render", "railway", "aws", "hosting", "docker", "ci/cd", "production"),
    "search": ("search", "indexing", "filter"),
    "chat": ("chat", "websocket", "messaging"),
    "ui": ("ui", "frontend", "react", "dashboard", "listing", "listings"),
    "testing": ("test", "tests", "qa", "unit test", "integration test"),
    "docs_report": ("report", "ppt", "slides", "documentation", "docs"),
}

OPEN_TASK_STATUSES = {"open", "assigned", "in_progress", "blocked", "completion_unconfirmed"}


def _clean_task_phrase(raw: str) -> str:
    """Normalizes a candidate dependency endpoint phrase without domain hardcoding."""
    txt = raw.strip(" \t\r\n.,:;!?\"'")
    txt = re.sub(
        r"^(?:the|a|an|work\s+on|finishing|completing|building|fixing|implementing)\s+",
        "",
        txt,
        flags=re.IGNORECASE,
    )
    txt = re.sub(
        r"\s+(?:is\s+done|is\s+ready|is\s+complete|is\s+completed|finishes|completes|lands|first|before\s+anything)$",
        "",
        txt,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", txt).strip(" \t\r\n.,:;!?")


def _infer_module_name(text: str) -> str | None:
    low = (text or "").lower()
    for mod, hints in MODULE_HINTS.items():
        if any(re.search(rf"\b{re.escape(h)}\b", low) for h in hints):
            return mod
    return None


def _normalize_milestone_key(raw_title: str) -> tuple[str, str]:
    """Produces a stable human title + canonical key for grouping milestone updates."""
    low = raw_title.lower()
    if "demo" in low:
        return "Demo Day", "demo_day"
    if "report" in low or "ppt" in low:
        return "Report Submission", "report_submission"
    if "deploy" in low or "go-live" in low or "go live" in low:
        return "Deployment", "deployment"
    if "meet" in low:
        return "Team Meeting", "team_meeting"

    cleaned = re.sub(r"[^a-z0-9 ]", " ", low)
    ms_stop = {
        "the", "for", "on", "by", "to", "is", "are", "due", "target", "milestone", "deadline",
        "completed", "done", "shipped", "submitted", "finished", "launched", "passed", "live",
        "prepone", "preponed", "postpone", "postponed", "delayed", "delay", "blocked", "risk", "at",
        "updated", "changed", "correction", "corrected", "now", "planned", "moved",
        *MONTH_MAP.keys(),
    }
    words = [
        w for w in cleaned.split()
        if len(w) >= 2 and not w.isdigit() and w not in ms_stop
    ]
    if not words:
        return raw_title.strip()[:48] or "Project Milestone", "project_milestone"
    slug = "_".join(words[:3])
    title = " ".join(w.capitalize() for w in words[:3])
    return title, slug


class ExecutionService:
    """
    Phase 11 Project Execution Intelligence:
    - Directed task dependency mapping with explicit vs inferred distinction & cycle detection
    - Logical milestone tracking with change history and honest passed-date handling
    - Evidence-only team workload and responsibility distribution (never invents productivity scores)
    """

    @staticmethod
    def _ensure_evidence(workspace_id: str, source_id: str, target_type: str, target_id: str, excerpt: str) -> str:
        col = "message_id" if target_type == "message" else "block_id"
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                f"SELECT id FROM evidence_references WHERE workspace_id = ? AND {col} = ? LIMIT 1",
                (workspace_id, target_id),
            )
            row = cur.fetchone()
            if row:
                return row["id"]
        payload = (
            EvidenceReferenceCreate(source_id=source_id, message_id=target_id, excerpt=excerpt[:500])
            if target_type == "message"
            else EvidenceReferenceCreate(source_id=source_id, block_id=target_id, excerpt=excerpt[:500])
        )
        return EvidenceRepository.create_evidence(workspace_id, payload).id

    @staticmethod
    def _match_or_register_task(
        workspace_id: str,
        phrase: str,
        occurred_at: str,
        source_id: str,
        evidence_id: str,
        allow_create: bool = True,
    ) -> dict | None:
        cleaned = _clean_task_phrase(phrase)
        if not cleaned or len(cleaned) < 2:
            return None
        # Reject pure time phrases like "3 days", "tomorrow", "friday", or long non-task sentences
        if re.match(r"^\d+\s+(?:day|days|week|weeks|hour|hours)$", cleaned, re.IGNORECASE):
            return None
        if len(cleaned.split()) > 6:
            return None

        norm = ExtractionService._normalize_title(cleaned)
        if not norm or len(norm) < 2:
            return None

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM tasks WHERE workspace_id = ?", (workspace_id,))
            existing_rows = [dict(r) for r in cur.fetchall()]

        # 1. Exact or substring normalized match
        for r in existing_rows:
            nt = r["normalized_title"]
            if nt == norm or (len(norm) >= 4 and (norm in nt or nt in norm)):
                return r

        # 2. Strong token overlap match (avoids merging distinct tasks like 'Task Beta' into 'Beta Rollout')
        p_tokens = {w for w in re.findall(r"[a-z0-9]+", norm) if len(w) >= 3 and w not in {"task", "step", "stage"}}
        best_row = None
        best_ratio = 0.0
        for r in existing_rows:
            t_tokens = {w for w in re.findall(r"[a-z0-9]+", r["normalized_title"]) if len(w) >= 3 and w not in {"task", "step", "stage"}}
            if not p_tokens or not t_tokens:
                continue
            ov = len(p_tokens.intersection(t_tokens))
            ratio = ov / max(len(p_tokens), len(t_tokens))
            if ratio > best_ratio:
                best_ratio = ratio
                best_row = r
        if best_row and best_ratio >= 0.75:
            return best_row

        if not allow_create:
            return None

        # Register clean task record backed by the mentioning evidence
        _, proj = CanonicalRepository.append_task_event(
            workspace_id,
            TaskEventCreate(
                event_type="CREATED",
                title=cleaned[:80],
                normalized_title=norm,
                status_value="open",
                description=f"Task referenced in dependency/execution evidence: {cleaned}",
                occurred_at=occurred_at,
                source_id=source_id,
                evidence_id=evidence_id,
            ),
        )
        return proj.model_dump()

    @staticmethod
    def _parse_dependency_clauses(clause: str) -> list[tuple[str, str, str, bool, float]]:
        """
        Extracts (upstream_phrase, downstream_phrase, dependency_type, is_inferred, confidence)
        from a single clause.
        """
        results: list[tuple[str, str, str, bool, float]] = []
        txt = clause.strip()
        if len(txt) < 8:
            return results

        # Ignore time expressions like "3 days before demo day"
        if re.search(r"\b\d+\s+(?:day|days|week|weeks)\s+before\b", txt, re.IGNORECASE):
            return results

        # 1. Explicit: "<downstream> blocked by / depends on / waiting on / requires <upstream>"
        m1 = re.search(
            r"([A-Za-z0-9_ /&+-]{2,50}?)\s+(?:is\s+|are\s+|gets?\s+)?(blocked\s+by|blocked\s+on|depends\s+on|waiting\s+on|waiting\s+for|requires)\s+([A-Za-z0-9_ /&+-]{2,50}?)(?:$|[,;.\n])",
            txt,
            re.IGNORECASE,
        )
        if m1:
            downstream, marker, upstream = m1.group(1), m1.group(2).lower(), m1.group(3)
            dep_type = "blocks" if "block" in marker else ("requires" if "require" in marker else "depends_on")
            results.append((upstream, downstream, dep_type, False, 0.92))
            return results

        # 2. Explicit gate: "<downstream> cannot start/deploy/proceed until/without <upstream>"
        m2 = re.search(
            r"([A-Za-z0-9_ /&+-]{2,50}?)\s+(?:cannot|can't|won't)\s+(?:start|proceed|deploy|ship|launch|run)\s+(?:until|without)\s+([A-Za-z0-9_ /&+-]{2,50}?)(?:$|[,;.\n])",
            txt,
            re.IGNORECASE,
        )
        if m2:
            results.append((m2.group(2), m2.group(1), "blocks", False, 0.9))
            return results

        # 3. Explicit forward: "<upstream> blocks / is prerequisite for / must finish before <downstream>"
        m3 = re.search(
            r"([A-Za-z0-9_ /&+-]{2,50}?)\s+(blocks|is\s+blocking|is\s+a\s+prerequisite\s+for|must\s+(?:finish|complete|land)\s+before|prerequisite\s+for)\s+([A-Za-z0-9_ /&+-]{2,50}?)(?:$|[,;.\n])",
            txt,
            re.IGNORECASE,
        )
        if m3:
            dep_type = "blocks" if "block" in m3.group(2).lower() else "requires"
            results.append((m3.group(1), m3.group(3), dep_type, False, 0.92))
            return results

        # 4. Inferred sequencing: "first X then Y" / "once X is ready, start/do Y" / "X should happen after Y"
        m4 = re.search(
            r"\b(?:first|pehle)\s+([A-Za-z0-9_ /&+-]{2,40}?)\s*(?:,|then|uske\s+baad)\s+([A-Za-z0-9_ /&+-]{2,40}?)(?:$|[,;.\n])",
            txt,
            re.IGNORECASE,
        )
        if m4:
            results.append((m4.group(1), m4.group(2), "requires", True, 0.68))
            return results

        m5 = re.search(
            r"\bonce\s+([A-Za-z0-9_ /&+-]{2,40}?)\s+(?:is\s+ready|is\s+done|finishes|completes),\s*(?:we\s+can\s+(?:start|do)|start|do)?\s*([A-Za-z0-9_ /&+-]{2,40}?)(?:$|[,;.\n])",
            txt,
            re.IGNORECASE,
        )
        if m5:
            results.append((m5.group(1), m5.group(2), "requires", True, 0.7))
            return results

        return results

    @staticmethod
    def _upsert_dependency_edge(
        workspace_id: str,
        from_task_id: str,
        to_task_id: str,
        dependency_type: str,
        rationale: str,
        occurred_at: str,
        source_id: str,
        evidence_id: str,
        is_inferred: bool,
        confidence: float,
        module_name: str | None = None,
    ) -> tuple[str, bool]:
        """Inserts a directed edge idempotently unless an exact or user-removed edge already exists."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT id, is_removed, is_user_confirmed, is_inferred
                FROM dependency_edges
                WHERE workspace_id = ? AND from_task_id = ? AND to_task_id = ?
                LIMIT 1
                """,
                (workspace_id, from_task_id, to_task_id),
            )
            existing = cur.fetchone()
            if existing:
                # Never overwrite a user-reviewed or user-removed edge
                if existing["is_removed"] or existing["is_user_confirmed"]:
                    return existing["id"], False
                if existing["is_inferred"] and not is_inferred:
                    cur.execute(
                        """
                        UPDATE dependency_edges
                        SET dependency_type = ?, is_inferred = 0, validation_state = 'confirmed',
                            confidence = ?, rationale = ?, evidence_id = ?
                        WHERE id = ?
                        """,
                        (dependency_type, confidence, rationale, evidence_id, existing["id"]),
                    )
                return existing["id"], False

            edge_id = str(uuid.uuid4())
            val_state = "inferred" if is_inferred else "confirmed"
            cur.execute(
                """
                INSERT INTO dependency_edges (
                    id, workspace_id, from_task_id, to_task_id, dependency_type, rationale,
                    occurred_at, recorded_at, valid_from, extraction_method, confidence,
                    validation_state, schema_version, source_id, evidence_id,
                    is_inferred, is_user_confirmed, is_removed, module_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'deterministic_rule', ?, ?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (
                    edge_id, workspace_id, from_task_id, to_task_id, dependency_type, rationale,
                    occurred_at, now, occurred_at, confidence, val_state, SCHEMA_VERSION,
                    source_id, evidence_id, 1 if is_inferred else 0, module_name,
                ),
            )
            return edge_id, True

    @classmethod
    def _extract_milestone_from_text(
        cls,
        workspace_id: str,
        text: str,
        occurred_at: str,
        source_id: str,
        evidence_id: str,
        actor: str | None = None,
    ) -> bool:
        """Extracts logical milestone states, date changes, deliverables, and completions."""
        low = text.lower()
        has_ms_kw = any(re.search(rf"\b{re.escape(mk)}\b", low) for mk in MILESTONE_KEYWORDS)
        if not has_ms_kw:
            return False

        # Skip casual greetings or unrelated questions without milestone intent
        if text.strip().endswith("?") and "report" not in low and "demo" not in low and "release" not in low:
            return False

        # Find all date phrases in clauses (handles "Demo day 4 Dec so report 1 Dec", "Demo day 26 Nov, 27 nahi")
        clauses = re.split(r"(?:[.;\n]+|\bso\b|\band\b(?=\s+(?:report|demo|release|launch|deploy)))", text, flags=re.IGNORECASE)
        extracted_any = False
        prev_kw_clause: str | None = None

        for clause in clauses:
            c_clean = clause.strip()
            if not c_clean:
                continue
            c_low = c_clean.lower()
            c_has_kw = any(re.search(rf"\b{re.escape(mk)}\b", c_low) for mk in MILESTONE_KEYWORDS)
            if c_has_kw:
                prev_kw_clause = c_clean
            date_raw, date_iso, _ = ExtractionService._extract_date_phrase(c_clean, occurred_at)
            if not c_has_kw and not (date_raw and prev_kw_clause):
                continue

            has_comp = any(re.search(rf"\b{re.escape(w)}\b", c_low) for w in MILESTONE_COMPLETION_WORDS)
            has_risk = any(w in c_low for w in MILESTONE_RISK_WORDS)
            has_blocked = any(re.search(rf"\b{re.escape(w)}\b", c_low) for w in MILESTONE_BLOCKED_WORDS)

            # Skip weak passing mentions that carry neither a date nor completion/risk/block/deliverable signal
            is_deliverable_clause = any(dw in c_low for dw in ("deliverable", "chahiye", "required", "must include", "slides", "live deployed"))
            if not date_raw and not has_comp and not has_risk and not has_blocked and not is_deliverable_clause:
                continue

            # Identify logical milestone key (inheriting previous clause title if follow-up date fragment)
            title, m_key = _normalize_milestone_key(c_clean if c_has_kw else (prev_kw_clause or c_clean))
            now = datetime.now(timezone.utc).isoformat()

            with get_db() as conn:
                cur = conn.cursor()
                # Check if an event already exists for this exact milestone + evidence_id (idempotency)
                cur.execute(
                    "SELECT id FROM milestone_events WHERE workspace_id = ? AND milestone_key = ? AND evidence_id = ? LIMIT 1",
                    (workspace_id, m_key, evidence_id),
                )
                if cur.fetchone():
                    continue

                cur.execute(
                    """
                    SELECT * FROM milestones
                    WHERE workspace_id = ? AND (milestone_key = ? OR LOWER(title) = LOWER(?))
                    ORDER BY occurred_at DESC LIMIT 1
                    """,
                    (workspace_id, m_key, title),
                )
                existing_ms = cur.fetchone()

                # Determine new milestone status cleanly
                if has_comp and "not " not in c_low and "nahi" not in c_low and "pending" not in c_low:
                    status_val = "completed"
                    ev_type = "COMPLETED"
                    actual_iso = date_iso or (occurred_at[:10] if occurred_at else None)
                elif has_blocked:
                    status_val = "blocked"
                    ev_type = "BLOCKED"
                    actual_iso = None
                elif has_risk:
                    status_val = "at_risk"
                    ev_type = "AT_RISK"
                    actual_iso = None
                elif existing_ms and date_iso and existing_ms["target_date_iso"] and date_iso != existing_ms["target_date_iso"]:
                    status_val = "planned" if existing_ms["status"] not in ("completed", "blocked") else existing_ms["status"]
                    ev_type = "DATE_CHANGED"
                    actual_iso = None
                elif is_deliverable_clause and existing_ms:
                    status_val = existing_ms["status"]
                    ev_type = "DELIVERABLE_UPDATED"
                    actual_iso = None
                elif date_raw:
                    status_val = "planned"
                    ev_type = "PLANNED"
                    actual_iso = None
                else:
                    status_val = "unknown"
                    ev_type = "PLANNED"
                    actual_iso = None

                deliverable_txt = c_clean if is_deliverable_clause else None
                note_parts = []
                if existing_ms and ev_type == "DATE_CHANGED":
                    note_parts.append(f"Target date updated from {existing_ms['target_date_iso'] or existing_ms['target_date_raw']} to {date_iso or date_raw}.")
                if has_comp and actual_iso:
                    note_parts.append(f"Explicitly marked completed ({actual_iso}).")

                if existing_ms:
                    ms_id = existing_ms["id"]
                    if not existing_ms["is_user_confirmed"]:
                        new_target_raw = date_raw or existing_ms["target_date_raw"]
                        new_target_iso = date_iso or existing_ms["target_date_iso"]
                        new_actual = actual_iso or existing_ms["actual_date_iso"]
                        new_deliv = deliverable_txt or existing_ms["expected_deliverables"]
                        cur.execute(
                            """
                            UPDATE milestones
                            SET milestone_key = ?,
                                target_date_raw = ?,
                                target_date_iso = ?,
                                actual_date_iso = ?,
                                expected_deliverables = ?,
                                status = ?,
                                occurred_at = CASE WHEN occurred_at < ? THEN ? ELSE occurred_at END,
                                evidence_id = ?
                            WHERE id = ?
                            """,
                            (
                                m_key, new_target_raw, new_target_iso, new_actual, new_deliv,
                                status_val, occurred_at, occurred_at, evidence_id, ms_id,
                            ),
                        )
                else:
                    ms_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO milestones (
                            id, workspace_id, title, milestone_key, target_date_raw, target_date_iso,
                            actual_date_iso, expected_deliverables, status, occurred_at, recorded_at,
                            valid_from, extraction_method, confidence, validation_state,
                            is_user_confirmed, schema_version, source_id, evidence_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'deterministic_rule', 0.92, 'validated', 0, ?, ?, ?)
                        """,
                        (
                            ms_id, workspace_id, title, m_key, date_raw, date_iso,
                            actual_iso, deliverable_txt, status_val, occurred_at, now,
                            occurred_at, SCHEMA_VERSION, source_id, evidence_id,
                        ),
                    )

                # Always append immutable MilestoneEvent row
                cur.execute(
                    """
                    INSERT INTO milestone_events (
                        id, workspace_id, milestone_id, milestone_key, event_type, title,
                        target_date_raw, target_date_iso, actual_date_iso, expected_deliverables,
                        status_value, note, actor, occurred_at, recorded_at,
                        extraction_method, confidence, validation_state, is_user_confirmed,
                        source_id, evidence_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'deterministic_rule', 0.92, 'validated', 0, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), workspace_id, ms_id, m_key, ev_type, title,
                        date_raw, date_iso, actual_iso, deliverable_txt,
                        status_val, " ".join(note_parts) or c_clean[:200], actor, occurred_at, now,
                        source_id, evidence_id,
                    ),
                )
                extracted_any = True

        return extracted_any

    @classmethod
    def sync_execution_intelligence(cls, workspace_id: str, force: bool = False) -> dict[str, Any]:
        """
        Extracts directed task dependencies (messages & document blocks), reconciles logical
        milestones + milestone_events, and tags inferred modules on tasks. Idempotent.
        """
        # Ensure base tasks exist if sources are already ingested
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM tasks WHERE workspace_id = ?", (workspace_id,))
            has_tasks = cur.fetchone()[0] > 0
            cur.execute("SELECT COUNT(*) FROM sources WHERE workspace_id = ?", (workspace_id,))
            has_sources = cur.fetchone()[0] > 0
        if has_sources and not has_tasks:
            try:
                ExtractionService.run_incremental(workspace_id)
            except Exception:
                pass

        with get_db() as conn:
            cur = conn.cursor()
            # Backfill legacy Phase 6 milestone rows into milestone_events if milestone_events is empty for them
            cur.execute(
                """
                SELECT * FROM milestones m
                WHERE m.workspace_id = ?
                  AND NOT EXISTS (
                      SELECT 1 FROM milestone_events me WHERE me.milestone_id = m.id
                  )
                """,
                (workspace_id,),
            )
            orphan_ms = [dict(r) for r in cur.fetchall()]
            now = datetime.now(timezone.utc).isoformat()
            for om in orphan_ms:
                title, m_key = _normalize_milestone_key(om["title"])
                cur.execute(
                    "UPDATE milestones SET milestone_key = ? WHERE id = ?",
                    (m_key, om["id"]),
                )
                cur.execute(
                    """
                    INSERT INTO milestone_events (
                        id, workspace_id, milestone_id, milestone_key, event_type, title,
                        target_date_raw, target_date_iso, actual_date_iso, status_value,
                        note, occurred_at, recorded_at, source_id, evidence_id
                    ) VALUES (?, ?, ?, ?, 'PLANNED', ?, ?, ?, ?, ?, 'Initial extracted milestone', ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), workspace_id, om["id"], m_key, title,
                        om["target_date_raw"], om["target_date_iso"], om["actual_date_iso"],
                        om["status"], om["occurred_at"], now, om["source_id"], om["evidence_id"],
                    ),
                )

            # Backfill task module_name when missing
            cur.execute("SELECT id, title, normalized_title, blocker_summary, module_name FROM tasks WHERE workspace_id = ?", (workspace_id,))
            for tr in cur.fetchall():
                if not tr["module_name"]:
                    mod = _infer_module_name(f"{tr['title']} {tr['normalized_title']} {tr['blocker_summary'] or ''}")
                    if mod:
                        cur.execute("UPDATE tasks SET module_name = ? WHERE id = ?", (mod, tr["id"]))

            # Active messages + active document blocks in chronological order
            cur.execute(
                """
                SELECT m.id, m.source_id, m.sender, m.content AS txt, m.occurred_at, 'message' AS kind
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0 AND m.is_media = 0
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                ORDER BY m.occurred_at ASC, m.line_start ASC
                """,
                (workspace_id,),
            )
            items = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT db.id, db.source_id, NULL AS sender, db.content AS txt, db.recorded_at AS occurred_at, 'document_block' AS kind
                FROM document_blocks db
                JOIN sources s ON s.id = db.source_id
                WHERE db.workspace_id = ?
                  AND (s.current_version_id IS NULL OR db.source_version_id = s.current_version_id)
                ORDER BY db.recorded_at ASC, db.rowid ASC
                """,
                (workspace_id,),
            )
            items.extend(dict(r) for r in cur.fetchall())

        deps_added = 0
        ms_events_added = 0

        for it in items:
            txt = (it["txt"] or "").strip()
            if not txt:
                continue
            ev_id = cls._ensure_evidence(workspace_id, it["source_id"], it["kind"], it["id"], txt)
            occ = it["occurred_at"] or datetime.now(timezone.utc).isoformat()

            # 1. Dependency extraction per clause (splitting compound 'and'/'&' task lists cleanly)
            for clause in re.split(r"(?:[.;\n]+)", txt):
                parsed_deps = cls._parse_dependency_clauses(clause)
                for up_phrase, down_phrase, dep_type, is_inferred, conf in parsed_deps:
                    up_parts = (
                        [p.strip() for p in re.split(r"\s+(?:and|&)\s+", up_phrase) if p.strip()]
                        if re.search(r"\s+(?:and|&)\s+", up_phrase, re.IGNORECASE)
                        and not cls._match_or_register_task(workspace_id, up_phrase, occ, it["source_id"], ev_id, allow_create=False)
                        else [up_phrase]
                    )
                    down_parts = (
                        [p.strip() for p in re.split(r"\s+(?:and|&)\s+", down_phrase) if p.strip()]
                        if re.search(r"\s+(?:and|&)\s+", down_phrase, re.IGNORECASE)
                        and not cls._match_or_register_task(workspace_id, down_phrase, occ, it["source_id"], ev_id, allow_create=False)
                        else [down_phrase]
                    )
                    mod = _infer_module_name(clause)
                    for up_p in up_parts:
                        up_task = cls._match_or_register_task(workspace_id, up_p, occ, it["source_id"], ev_id, allow_create=True)
                        if not up_task:
                            continue
                        for down_p in down_parts:
                            down_task = cls._match_or_register_task(workspace_id, down_p, occ, it["source_id"], ev_id, allow_create=True)
                            if not down_task or up_task["id"] == down_task["id"]:
                                continue
                            _, inserted = cls._upsert_dependency_edge(
                                workspace_id=workspace_id,
                                from_task_id=up_task["id"],
                                to_task_id=down_task["id"],
                                dependency_type=dep_type,
                                rationale=clause.strip()[:200],
                                occurred_at=occ,
                                source_id=it["source_id"],
                                evidence_id=ev_id,
                                is_inferred=is_inferred,
                                confidence=conf,
                                module_name=mod,
                            )
                            if inserted:
                                deps_added += 1

            # 2. Logical milestone extraction & date-change reconciliation
            if cls._extract_milestone_from_text(
                workspace_id, txt, occ, it["source_id"], ev_id, actor=it["sender"]
            ):
                ms_events_added += 1

        return {"dependencies_added": deps_added, "milestone_events_added": ms_events_added}

    @staticmethod
    def _detect_cycles(edges: list[dict], tasks_by_id: dict[str, dict]) -> list[dict]:
        """Detects directed dependency cycles cleanly without ever deleting edges."""
        adj: dict[str, list[dict]] = {}
        for e in edges:
            adj.setdefault(e["from_task_id"], []).append(e)

        cycles_found: list[dict] = []
        seen_signatures: set[tuple[str, ...]] = set()

        def dfs(start: str, cur: str, path_nodes: list[str], path_edges: list[str], visiting: set[str]):
            for edge in adj.get(cur, []):
                nxt = edge["to_task_id"]
                if nxt == start:
                    # Normalize signature by minimum task ID rotation so duplicates collapse
                    min_idx = path_nodes.index(min(path_nodes))
                    sig = tuple(path_nodes[min_idx:] + path_nodes[:min_idx])
                    if sig not in seen_signatures:
                        seen_signatures.add(sig)
                        full_ids = path_nodes + [start]
                        cycles_found.append({
                            "task_ids": full_ids,
                            "task_titles": [tasks_by_id.get(tid, {}).get("title", tid) for tid in full_ids],
                            "edge_ids": path_edges + [edge["id"]],
                            "message": (
                                "Dependency cycle detected: "
                                + " -> ".join(tasks_by_id.get(tid, {}).get("title", tid) for tid in full_ids)
                                + ". Review and confirm/remove a conflicting edge."
                            ),
                        })
                elif nxt not in visiting and len(path_nodes) < 10:
                    visiting.add(nxt)
                    dfs(start, nxt, path_nodes + [nxt], path_edges + [edge["id"]], visiting)
                    visiting.remove(nxt)

        for node_id in sorted(adj.keys()):
            dfs(node_id, node_id, [node_id], [], {node_id})

        return cycles_found

    @staticmethod
    def _compute_task_chains(
        edges: list[dict],
        tasks_by_id: dict[str, dict],
        target_task_id: str | None = None,
    ) -> dict[str, dict]:
        """Computes cycle-safe upstream blockers and downstream affected tasks."""
        outgoing: dict[str, list[dict]] = {}
        incoming: dict[str, list[dict]] = {}
        relevant_ids: set[str] = set()

        for e in edges:
            outgoing.setdefault(e["from_task_id"], []).append(e)
            incoming.setdefault(e["to_task_id"], []).append(e)
            relevant_ids.add(e["from_task_id"])
            relevant_ids.add(e["to_task_id"])

        if target_task_id:
            eval_ids = [target_task_id] if target_task_id in tasks_by_id else []
        else:
            eval_ids = sorted(relevant_ids)

        chains: dict[str, dict] = {}
        for tid in eval_ids:
            # Upstream blockers (BFS backwards)
            up_list = []
            seen_up = {tid}
            q_up: deque[tuple[str, int]] = deque([(tid, 0)])
            while q_up:
                cur_id, d = q_up.popleft()
                for e in incoming.get(cur_id, []):
                    src = e["from_task_id"]
                    if src not in seen_up:
                        seen_up.add(src)
                        t_info = tasks_by_id.get(src, {})
                        up_list.append({
                            "task_id": src,
                            "title": t_info.get("title", src),
                            "current_status": t_info.get("current_status", "unknown"),
                            "owner_name": t_info.get("current_owner_name"),
                            "depth": d + 1,
                            "edge_id": e["id"],
                            "dependency_type": e["dependency_type"],
                            "is_inferred": bool(e["is_inferred"]),
                            "evidence_id": e["evidence_id"],
                        })
                        q_up.append((src, d + 1))

            # Downstream affected (BFS forwards)
            down_list = []
            seen_down = {tid}
            q_down: deque[tuple[str, int]] = deque([(tid, 0)])
            while q_down:
                cur_id, d = q_down.popleft()
                for e in outgoing.get(cur_id, []):
                    dst = e["to_task_id"]
                    if dst not in seen_down:
                        seen_down.add(dst)
                        t_info = tasks_by_id.get(dst, {})
                        down_list.append({
                            "task_id": dst,
                            "title": t_info.get("title", dst),
                            "current_status": t_info.get("current_status", "unknown"),
                            "owner_name": t_info.get("current_owner_name"),
                            "depth": d + 1,
                            "edge_id": e["id"],
                            "dependency_type": e["dependency_type"],
                            "is_inferred": bool(e["is_inferred"]),
                            "evidence_id": e["evidence_id"],
                        })
                        q_down.append((dst, d + 1))

            chains[tid] = {
                "task_id": tid,
                "task_title": tasks_by_id.get(tid, {}).get("title", tid),
                "upstream_blockers": up_list,
                "downstream_affected": down_list,
            }

        return chains

    @classmethod
    def get_dependencies_overview(
        cls,
        workspace_id: str,
        task_id: str | None = None,
        dependency_type: str | None = None,
        include_inferred: bool = True,
        include_removed: bool = False,
        module: str | None = None,
        auto_sync: bool = True,
    ) -> dict[str, Any]:
        if auto_sync:
            cls.sync_execution_intelligence(workspace_id)

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM tasks WHERE workspace_id = ? ORDER BY title ASC", (workspace_id,))
            all_tasks = [dict(r) for r in cur.fetchall()]
            tasks_by_id = {t["id"]: t for t in all_tasks}

            clauses = ["de.workspace_id = ?"]
            params: list[Any] = [workspace_id]
            if not include_removed:
                clauses.append("de.is_removed = 0")
            if not include_inferred:
                clauses.append("de.is_inferred = 0")
            if dependency_type:
                clauses.append("de.dependency_type = ?")
                params.append(dependency_type)
            if module:
                clauses.append("(de.module_name = ? OR t_from.module_name = ? OR t_to.module_name = ?)")
                params.extend([module, module, module])
            if task_id:
                clauses.append("(de.from_task_id = ? OR de.to_task_id = ?)")
                params.extend([task_id, task_id])

            cur.execute(
                f"""
                SELECT de.*,
                       t_from.title AS from_task_title, t_from.current_status AS from_task_status,
                       t_from.current_owner_name AS from_task_owner, t_from.module_name AS from_module,
                       t_to.title AS to_task_title, t_to.current_status AS to_task_status,
                       t_to.current_owner_name AS to_task_owner, t_to.module_name AS to_module
                FROM dependency_edges de
                JOIN tasks t_from ON t_from.id = de.from_task_id
                JOIN tasks t_to ON t_to.id = de.to_task_id
                WHERE {' AND '.join(clauses)}
                ORDER BY de.is_inferred ASC, de.confidence DESC, de.occurred_at DESC
                """,
                params,
            )
            edges = [dict(r) for r in cur.fetchall()]

            # Active workspace edges unfiltered for accurate cycle & chain detection
            cur.execute(
                "SELECT * FROM dependency_edges WHERE workspace_id = ? AND is_removed = 0",
                (workspace_id,),
            )
            active_edges = [dict(r) for r in cur.fetchall()]

        for e in edges:
            cit = EvidenceRepository.resolve_citation(workspace_id, e["evidence_id"])
            e["citation"] = cit.model_dump() if cit else None
            e["is_inferred"] = bool(e["is_inferred"])
            e["is_user_confirmed"] = bool(e["is_user_confirmed"])
            e["is_removed"] = bool(e["is_removed"])
            e["upstream_task_id"] = e["from_task_id"]
            e["downstream_task_id"] = e["to_task_id"]

        cycles = cls._detect_cycles(active_edges, tasks_by_id)
        chains = cls._compute_task_chains(active_edges, tasks_by_id, target_task_id=task_id)

        return {
            "workspace_id": workspace_id,
            "edges": edges,
            "tasks": all_tasks,
            "cycles": cycles,
            "has_cycles": len(cycles) > 0,
            "chains": chains,
            "counts": {
                "total_active_edges": len(active_edges),
                "explicit_edges": sum(1 for e in active_edges if not e["is_inferred"]),
                "inferred_edges": sum(1 for e in active_edges if e["is_inferred"]),
                "user_confirmed_edges": sum(1 for e in active_edges if e["is_user_confirmed"]),
                "cycle_count": len(cycles),
            },
            "empty_state_note": (
                "No dependency evidence is recorded yet. An empty graph means no explicit or inferred dependency "
                "statements were found in current workspace sources, not that no dependencies exist."
                if not active_edges else None
            ),
        }

    @staticmethod
    def add_manual_dependency(
        workspace_id: str,
        from_task_id: str,
        to_task_id: str,
        dependency_type: str,
        evidence_id: str,
        rationale: str = "",
        actor: str = "user",
    ) -> dict[str, Any]:
        if from_task_id == to_task_id:
            raise ValueError("Self-dependency (task depending on itself) is not allowed.")
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id, title, module_name FROM tasks WHERE id = ? AND workspace_id = ?", (from_task_id, workspace_id))
            t_from = cur.fetchone()
            cur.execute("SELECT id, title, module_name FROM tasks WHERE id = ? AND workspace_id = ?", (to_task_id, workspace_id))
            t_to = cur.fetchone()
            if not t_from or not t_to:
                raise ValueError("Both from_task_id and to_task_id must exist in this workspace.")

            cur.execute(
                "SELECT id, source_id FROM evidence_references WHERE id = ? AND workspace_id = ?",
                (evidence_id, workspace_id),
            )
            ev = cur.fetchone()
            if not ev:
                raise ValueError(f"Evidence '{evidence_id}' not found in workspace '{workspace_id}'.")

            edge_id = str(uuid.uuid4())
            mod = t_to["module_name"] or t_from["module_name"]
            cur.execute(
                """
                INSERT INTO dependency_edges (
                    id, workspace_id, from_task_id, to_task_id, dependency_type, rationale,
                    occurred_at, recorded_at, valid_from, extraction_method, confidence,
                    validation_state, schema_version, source_id, evidence_id,
                    is_inferred, is_user_confirmed, is_removed, module_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'user_correction', 1.0, 'user_confirmed', ?, ?, ?, 0, 1, 0, ?)
                """,
                (
                    edge_id, workspace_id, from_task_id, to_task_id, dependency_type,
                    rationale or f"User added dependency: {t_from['title']} -> {t_to['title']}",
                    now, now, now, SCHEMA_VERSION, ev["source_id"], evidence_id, mod,
                ),
            )
            cur.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'DEPENDENCY_ADDED', 'dependency_edge', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, edge_id,
                    json.dumps(None),
                    json.dumps({"from_task_id": from_task_id, "to_task_id": to_task_id, "dependency_type": dependency_type}),
                    rationale or "User added evidence-backed dependency",
                    now,
                ),
            )
        return {"id": edge_id, "from_task_id": from_task_id, "to_task_id": to_task_id, "dependency_type": dependency_type}

    @staticmethod
    def review_dependency(
        workspace_id: str,
        edge_id: str,
        action: str,  # confirm | correct | remove | restore
        dependency_type: str | None = None,
        swap_direction: bool = False,
        rationale: str | None = None,
        reason: str = "",
        actor: str = "user",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM dependency_edges WHERE id = ? AND workspace_id = ?", (edge_id, workspace_id))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"Dependency edge '{edge_id}' not found in workspace '{workspace_id}'.")

            prev_state = dict(row)
            if action == "remove":
                cur.execute(
                    "UPDATE dependency_edges SET is_removed = 1, removed_reason = ?, is_user_confirmed = 1 WHERE id = ?",
                    (reason or "Removed by user review", edge_id),
                )
                audit_action = "DEPENDENCY_REMOVED"
            elif action == "restore":
                cur.execute(
                    "UPDATE dependency_edges SET is_removed = 0, removed_reason = NULL, is_user_confirmed = 1 WHERE id = ?",
                    (edge_id,),
                )
                audit_action = "DEPENDENCY_RESTORED"
            elif action == "confirm":
                cur.execute(
                    """
                    UPDATE dependency_edges
                    SET is_inferred = 0, is_user_confirmed = 1, validation_state = 'user_confirmed', confidence = 1.0
                    WHERE id = ?
                    """,
                    (edge_id,),
                )
                audit_action = "DEPENDENCY_CONFIRMED"
            elif action == "correct":
                new_from = row["to_task_id"] if swap_direction else row["from_task_id"]
                new_to = row["from_task_id"] if swap_direction else row["to_task_id"]
                new_type = dependency_type or row["dependency_type"]
                new_rat = rationale if rationale is not None else row["rationale"]
                cur.execute(
                    """
                    UPDATE dependency_edges
                    SET from_task_id = ?, to_task_id = ?, dependency_type = ?, rationale = ?,
                        is_inferred = 0, is_user_confirmed = 1, validation_state = 'user_confirmed', confidence = 1.0
                    WHERE id = ?
                    """,
                    (new_from, new_to, new_type, new_rat, edge_id),
                )
                audit_action = "DEPENDENCY_CORRECTED"
            else:
                raise ValueError(f"Unsupported review action '{action}'.")

            cur.execute("SELECT * FROM dependency_edges WHERE id = ?", (edge_id,))
            updated = dict(cur.fetchone())
            cur.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, ?, 'dependency_edge', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, audit_action, edge_id,
                    json.dumps(prev_state), json.dumps(updated), reason or f"Dependency {action}", now,
                ),
            )
        return updated

    @classmethod
    def list_milestones(
        cls,
        workspace_id: str,
        as_of_date: str | None = None,
        status: str | None = None,
        auto_sync: bool = True,
    ) -> list[dict[str, Any]]:
        """
        Lists logical milestones with full chronological history, deliverables, and honest
        passed-date semantics ('target date passed; completion not confirmed' rather than
        inventing completion or failure).
        """
        if auto_sync:
            cls.sync_execution_intelligence(workspace_id)

        ref_date = (as_of_date[:10] if as_of_date else datetime.now(timezone.utc).date().isoformat())

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM milestones WHERE workspace_id = ? ORDER BY COALESCE(target_date_iso, '9999-12-31') ASC, occurred_at ASC",
                (workspace_id,),
            )
            raw_rows = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT * FROM milestone_events WHERE workspace_id = ? ORDER BY occurred_at ASC, recorded_at ASC",
                (workspace_id,),
            )
            ev_rows = [dict(r) for r in cur.fetchall()]

        events_by_ms: dict[str, list[dict]] = {}
        for ev in ev_rows:
            cit = EvidenceRepository.resolve_citation(workspace_id, ev["evidence_id"])
            ev["citation"] = cit.model_dump() if cit else None
            events_by_ms.setdefault(ev["milestone_id"], []).append(ev)

        # Deduplicate logical milestones cleanly by milestone_key when older duplicate rows exist
        by_key: dict[str, dict[str, Any]] = {}
        for r in raw_rows:
            m_key = r.get("milestone_key") or _normalize_milestone_key(r["title"])[1]
            # Filter events if historical as_of_date provided
            hist = events_by_ms.get(r["id"], [])
            if as_of_date:
                bound = f"{as_of_date}T23:59:59" if len(as_of_date) == 10 else as_of_date
                hist = [e for e in hist if e["occurred_at"] <= bound]
                if not hist and r["occurred_at"] > bound:
                    continue

            cit = EvidenceRepository.resolve_citation(workspace_id, r["evidence_id"])
            latest_ev = hist[-1] if hist else None

            raw_status = (latest_ev["status_value"] if latest_ev else r["status"]) or "unknown"
            target_iso = (latest_ev["target_date_iso"] if latest_ev and latest_ev["target_date_iso"] else r["target_date_iso"])
            target_raw = (latest_ev["target_date_raw"] if latest_ev and latest_ev["target_date_raw"] else r["target_date_raw"])
            actual_iso = (latest_ev["actual_date_iso"] if latest_ev and latest_ev["actual_date_iso"] else r["actual_date_iso"])
            deliverables = next((e["expected_deliverables"] for e in reversed(hist) if e.get("expected_deliverables")), r.get("expected_deliverables"))

            target_passed = bool(target_iso and target_iso < ref_date)
            if raw_status == "completed":
                eff_status = "completed"
                status_note = f"Confirmed completed ({actual_iso or target_iso or 'recorded'})."
            elif raw_status == "blocked":
                eff_status = "blocked"
                status_note = "Milestone blocked according to project sources."
            elif target_passed and raw_status in ("planned", "confirmed", "in_progress", "at_risk", "unknown"):
                eff_status = "unknown" if raw_status == "unknown" else "completion_unconfirmed"
                status_note = f"Target date ({target_iso}) passed; completion not confirmed."
            else:
                eff_status = raw_status if raw_status != "confirmed" else "planned"
                status_note = r.get("status_note") or (
                    f"Target date {target_iso or target_raw}." if (target_iso or target_raw) else "Date not specified."
                )

            item = {
                **r,
                "milestone_key": m_key,
                "target_date_raw": target_raw,
                "target_date_iso": target_iso,
                "actual_date_iso": actual_iso,
                "expected_deliverables": deliverables,
                "status": eff_status,
                "raw_status": raw_status,
                "effective_status": eff_status,
                "target_date_passed": target_passed,
                "status_note": status_note,
                "history": hist,
                "citation": cit.model_dump() if cit else None,
            }

            if m_key not in by_key:
                by_key[m_key] = item
            else:
                # Merge history if multiple legacy rows shared key
                existing = by_key[m_key]
                merged_hist = sorted(existing["history"] + hist, key=lambda x: (x["occurred_at"], x["recorded_at"]))
                existing["history"] = merged_hist
                if item["occurred_at"] >= existing["occurred_at"]:
                    item["history"] = merged_hist
                    by_key[m_key] = item

        out = list(by_key.values())
        if status:
            out = [m for m in out if m["effective_status"] == status]
        out.sort(key=lambda m: (m["target_date_iso"] or "9999-12-31", m["occurred_at"]))
        return out

    @staticmethod
    def correct_milestone(
        workspace_id: str,
        milestone_id: str,
        status_value: str,
        target_date_iso: str | None = None,
        actual_date_iso: str | None = None,
        expected_deliverables: str | None = None,
        reason: str = "",
        evidence_id: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        allowed = {"planned", "at_risk", "in_progress", "blocked", "completed", "completion_unconfirmed", "unknown"}
        if status_value not in allowed:
            raise ValueError(f"Invalid milestone status '{status_value}'.")
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM milestones WHERE id = ? AND workspace_id = ?", (milestone_id, workspace_id))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"Milestone '{milestone_id}' not found in workspace '{workspace_id}'.")

            ev_id = evidence_id or row["evidence_id"]
            cur.execute("SELECT source_id FROM evidence_references WHERE id = ? AND workspace_id = ?", (ev_id, workspace_id))
            ev_row = cur.fetchone()
            if not ev_row:
                raise ValueError("Valid evidence_id in this workspace is required.")

            new_target = target_date_iso if target_date_iso is not None else row["target_date_iso"]
            new_actual = actual_date_iso if actual_date_iso is not None else row["actual_date_iso"]
            new_deliv = expected_deliverables if expected_deliverables is not None else row["expected_deliverables"]
            prev_state = dict(row)

            cur.execute(
                """
                UPDATE milestones
                SET status = ?, target_date_iso = ?, actual_date_iso = ?, expected_deliverables = ?,
                    is_user_confirmed = 1, validation_state = 'user_confirmed', status_note = ?
                WHERE id = ?
                """,
                (status_value, new_target, new_actual, new_deliv, reason or f"User updated milestone status to {status_value}", milestone_id),
            )
            cur.execute(
                """
                INSERT INTO milestone_events (
                    id, workspace_id, milestone_id, milestone_key, event_type, title,
                    target_date_raw, target_date_iso, actual_date_iso, expected_deliverables,
                    status_value, note, actor, occurred_at, recorded_at,
                    extraction_method, confidence, validation_state, is_user_confirmed,
                    source_id, evidence_id
                ) VALUES (?, ?, ?, ?, 'USER_CORRECTED', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'user_correction', 1.0, 'user_confirmed', 1, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, milestone_id, row["milestone_key"] or _normalize_milestone_key(row["title"])[1],
                    row["title"], row["target_date_raw"], new_target, new_actual, new_deliv,
                    status_value, reason or f"User corrected milestone status to {status_value}", actor, now, now,
                    ev_row["source_id"], ev_id,
                ),
            )
            cur.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, 'MILESTONE_CORRECTED', 'milestone', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, milestone_id,
                    json.dumps(prev_state),
                    json.dumps({"status": status_value, "target_date_iso": new_target, "actual_date_iso": new_actual}),
                    reason or "User milestone correction", now,
                ),
            )
        return next(m for m in ExecutionService.list_milestones(workspace_id, auto_sync=False) if m["id"] == milestone_id)

    @classmethod
    def get_workload_analysis(
        cls,
        workspace_id: str,
        start_date: str | None = None,
        end_date: str | None = None,
        owner: str | None = None,
        status: str | None = None,
        module: str | None = None,
    ) -> dict[str, Any]:
        """
        Computes strictly evidence-backed task ownership & responsibility distribution.
        Never calculates productivity/effort/quality from messages, speed, or emoji reactions.
        """
        cls.sync_execution_intelligence(workspace_id)
        tasks = CanonicalRepository.list_tasks(workspace_id, status=status, owner=owner)

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id, module_name, effort_label FROM tasks WHERE workspace_id = ?", (workspace_id,))
            extra_meta = {r["id"]: dict(r) for r in cur.fetchall()}
            cur.execute(
                "SELECT to_task_id FROM dependency_edges WHERE workspace_id = ? AND is_removed = 0",
                (workspace_id,),
            )
            blocked_by_edges = {r["to_task_id"] for r in cur.fetchall()}

        filtered: list[dict] = []
        modules_available: set[str] = set()
        owners_available: set[str] = set()

        for t in tasks:
            meta = extra_meta.get(t.id, {})
            mod = meta.get("module_name") or _infer_module_name(f"{t.title} {t.normalized_title}")
            if mod:
                modules_available.add(mod)
            if t.current_owner_name:
                owners_available.add(t.current_owner_name)

            # Apply date & module filters
            if start_date and t.occurred_at < start_date:
                continue
            if end_date:
                end_bound = f"{end_date}T23:59:59" if len(end_date) == 10 else end_date
                if t.occurred_at > end_bound:
                    continue
            if module and mod != module:
                continue

            effort = meta.get("effort_label") or "effort unknown"
            t_dict = t.model_dump()
            t_dict["module_name"] = mod or "general"
            t_dict["effort_label"] = effort
            t_dict["has_upstream_blocker"] = t.id in blocked_by_edges
            filtered.append(t_dict)

        by_owner: dict[str, list[dict]] = {}
        for t in filtered:
            key = t["current_owner_name"] or "Unassigned"
            by_owner.setdefault(key, []).append(t)

        owners_distribution = []
        for o_name, o_tasks in sorted(by_owner.items(), key=lambda x: (x[0] == "Unassigned", -len(x[1]), x[0])):
            open_cnt = sum(1 for t in o_tasks if t["current_status"] in OPEN_TASK_STATUSES)
            owners_distribution.append({
                "owner_name": o_name,
                "is_unassigned_bucket": o_name == "Unassigned",
                "total_tasks": len(o_tasks),
                "open_tasks_count": open_cnt,
                "assigned_count": sum(1 for t in o_tasks if t["current_status"] in ("assigned", "open")),
                "in_progress_count": sum(1 for t in o_tasks if t["current_status"] == "in_progress"),
                "blocked_count": sum(1 for t in o_tasks if t["current_status"] == "blocked" or t["has_upstream_blocker"]),
                "completed_count": sum(1 for t in o_tasks if t["current_status"] == "completed"),
                "completion_unconfirmed_count": sum(1 for t in o_tasks if t["current_status"] == "completion_unconfirmed"),
                "proposed_count": sum(1 for t in o_tasks if t["current_status"] == "proposed"),
                "conflicting_count": sum(1 for t in o_tasks if t["has_conflict"]),
                "effort_summary": "effort unknown" if all(t["effort_label"] == "effort unknown" for t in o_tasks) else "partial",
                "tasks": o_tasks,
            })

        explicit_ranked = sorted(
            [o for o in owners_distribution if not o["is_unassigned_bucket"]],
            key=lambda o: (-o["open_tasks_count"], -o["total_tasks"], o["owner_name"]),
        )

        unassigned_tasks = [t for t in filtered if t["current_status"] == "unassigned" or not t["current_owner_name"]]
        conflicting_tasks = [t for t in filtered if t["has_conflict"] or t["current_status"] == "conflicting"]
        blocked_tasks = [t for t in filtered if t["current_status"] == "blocked" or t["has_upstream_blocker"]]

        return {
            "workspace_id": workspace_id,
            "owners_distribution": owners_distribution,
            "most_open_tasks_owner": explicit_ranked[0] if explicit_ranked else None,
            "unassigned_tasks": unassigned_tasks,
            "conflicting_tasks": conflicting_tasks,
            "blocked_tasks": blocked_tasks,
            "filters_available": {
                "owners": sorted(owners_available),
                "modules": sorted(modules_available),
            },
            "totals": {
                "total_tasks": len(filtered),
                "explicitly_assigned_open": sum(o["open_tasks_count"] for o in explicit_ranked),
                "unassigned": len(unassigned_tasks),
                "conflicting": len(conflicting_tasks),
                "blocked": len(blocked_tasks),
            },
            "methodology_note": (
                "Responsibility analysis is computed strictly from explicit task ownership, assignment, and status "
                "evidence in project sources. No productivity, performance, or effort weights are inferred from "
                "message counts, reply latency, or reactions; tasks without recorded estimates display 'effort unknown'."
            ),
        }

    @classmethod
    def query_execution_for_question(cls, workspace_id: str, question: str) -> dict[str, Any] | None:
        """
        Structured execution intelligence responder for:
        - 'what blocks deployment?' / 'what blocks X?' / 'dependencies of X'
        - 'what milestone is coming next?' / 'next milestone'
        - 'who has the most explicitly assigned open tasks?' / 'workload'
        - 'which work is unassigned?' / 'unassigned tasks'
        Returns grounded summary + verified EvidenceReference IDs, or None if not an execution query.
        """
        low = question.lower().strip()
        is_dep_q = any(p in low for p in ("what blocks", "what is blocking", "blocks deployment", "dependencies of", "what depends on"))
        is_ms_q = any(p in low for p in ("milestone", "coming next", "next deadline", "upcoming deadline"))
        is_wl_q = any(p in low for p in ("most explicitly assigned", "most open tasks", "who has the most", "workload", "responsibility distribution"))
        is_unassigned_q = any(p in low for p in ("which work is unassigned", "unassigned work", "unassigned tasks", "nobody assigned", "no owner"))

        if not (is_dep_q or is_ms_q or is_wl_q or is_unassigned_q):
            return None

        cls.sync_execution_intelligence(workspace_id)

        # 1. Dependency / Blocker query ("what blocks deployment?", "what blocks X?")
        if is_dep_q:
            dep_data = cls.get_dependencies_overview(workspace_id, auto_sync=False)
            edges = dep_data["edges"]
            # Match target task from question tokens
            q_toks = {t for t in re.findall(r"[a-z0-9]+", low) if len(t) >= 3 and t not in {"what", "blocks", "blocking", "blocked", "depends", "dependencies", "which", "does"}}
            matched_edges = []
            for e in edges:
                to_low = f"{e['to_task_title']} {e['rationale'] or ''}".lower()
                from_low = f"{e['from_task_title']}".lower()
                if q_toks and any(qt in to_low or (qt.startswith("deploy") and "deploy" in to_low) for qt in q_toks):
                    matched_edges.append(e)
            if not matched_edges and edges and not q_toks:
                matched_edges = edges

            # Also check explicitly blocked tasks even if edge wasn't formed
            blocked_tasks = [
                t for t in dep_data["tasks"]
                if (t["current_status"] == "blocked" or t.get("blocker_summary"))
                and (not q_toks or any(qt in t["title"].lower() or (qt.startswith("deploy") and "deploy" in t["title"].lower()) for qt in q_toks))
            ]

            ev_ids = list(dict.fromkeys(
                [e["evidence_id"] for e in matched_edges if e.get("evidence_id")]
                + [eid for t in blocked_tasks for eid in CanonicalRepository.get_task(workspace_id, t["id"]).evidence_ids]
            ))
            if not ev_ids:
                return {"intent": "dependency", "found": False, "evidence_ids": [], "summary": None}

            lines = []
            for e in matched_edges:
                tag = "Inferred possible dependency" if e["is_inferred"] else "Explicit dependency"
                lines.append(
                    f"- {e['from_task_title']} ({e['dependency_type']}, {tag}) -> {e['to_task_title']} "
                    f"[\"{(e['rationale'] or '')[:100]}\"]"
                )
            for t in blocked_tasks:
                if t["id"] not in {e["to_task_id"] for e in matched_edges}:
                    lines.append(f"- Task '{t['title']}' status={t['current_status']} ({t.get('blocker_summary') or 'blocked'})")
            return {
                "intent": "dependency",
                "found": True,
                "evidence_ids": ev_ids[:8],
                "summary": "Recorded blockers / dependencies:\n" + "\n".join(lines),
            }

        # 2. Next milestone query ("what milestone is coming next?", "upcoming milestone")
        if is_ms_q:
            milestones = cls.list_milestones(workspace_id, auto_sync=False)
            if not milestones:
                return {"intent": "milestone", "found": False, "evidence_ids": [], "summary": None}
            upcoming = [m for m in milestones if not m["target_date_passed"] and m["effective_status"] != "completed"]
            passed_unconf = [m for m in milestones if m["target_date_passed"] and m["effective_status"] != "completed"]
            target_list = upcoming if upcoming else milestones
            ev_ids = list(dict.fromkeys(m["evidence_id"] for m in target_list[:5] if m.get("evidence_id")))
            lines = []
            for m in target_list[:4]:
                lines.append(
                    f"- {m['title']}: target {m['target_date_iso'] or m['target_date_raw'] or 'unknown'} "
                    f"(status: {m['effective_status']} — {m['status_note']})"
                )
            if upcoming and passed_unconf:
                lines.append(
                    f"Note: {len(passed_unconf)} earlier milestone target date(s) passed with completion unconfirmed "
                    f"({', '.join(m['title'] for m in passed_unconf)})."
                )
            return {
                "intent": "milestone",
                "found": True,
                "evidence_ids": ev_ids,
                "summary": "\n".join(lines),
            }

        # 3. Workload / most explicitly assigned open tasks
        if is_wl_q:
            wl = cls.get_workload_analysis(workspace_id)
            top = wl.get("most_open_tasks_owner")
            if not top or top["open_tasks_count"] == 0:
                return {"intent": "workload", "found": False, "evidence_ids": [], "summary": None}
            ev_ids = list(dict.fromkeys(
                eid for t in top["tasks"] if t["current_status"] in OPEN_TASK_STATUSES for eid in (t.get("evidence_ids") or [])
            ))
            open_titles = [f"{t['title']} ({t['current_status']}, {t['effort_label']})" for t in top["tasks"] if t["current_status"] in OPEN_TASK_STATUSES]
            # Check for ties
            tied = [
                o["owner_name"] for o in wl["owners_distribution"]
                if not o["is_unassigned_bucket"] and o["open_tasks_count"] == top["open_tasks_count"]
            ]
            summary = (
                f"{', '.join(tied)} has the most explicitly assigned open tasks ({top['open_tasks_count']} open task(s)): "
                f"{'; '.join(open_titles)}. Effort is marked unknown unless explicitly recorded."
            )
            return {
                "intent": "workload",
                "found": bool(ev_ids),
                "evidence_ids": ev_ids[:8],
                "summary": summary,
            }

        # 4. Unassigned work query ("which work is unassigned?", "unassigned tasks")
        if is_unassigned_q:
            wl = cls.get_workload_analysis(workspace_id)
            unassigned = wl["unassigned_tasks"]
            if not unassigned:
                return {"intent": "unassigned", "found": False, "evidence_ids": [], "summary": None}
            ev_ids = list(dict.fromkeys(eid for t in unassigned for eid in (t.get("evidence_ids") or [])))
            titles = [f"{t['title']} (status: {t['current_status']}, {t['effort_label']})" for t in unassigned]
            return {
                "intent": "unassigned",
                "found": bool(ev_ids),
                "evidence_ids": ev_ids[:8],
                "summary": f"Explicitly unassigned work ({len(unassigned)} item(s)): {'; '.join(titles)}.",
            }

        return None
