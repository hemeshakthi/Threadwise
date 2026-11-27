import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, Field
from src.backend.config import settings
from src.backend.database import get_db
from src.backend.telemetry import telemetry, workspace_cache
from src.backend.models.common import ExtractionMethod, ValidationState
from src.backend.models.evidence import EvidenceReferenceCreate
from src.backend.models.canonical import (
    TaskEventCreate,
    DecisionEventCreate,
    ExtractionRunDetail,
)
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.repositories.canonical_repo import CanonicalRepository

SCHEMA_VERSION = "1.0"
EXTRACTION_MODEL_VERSION = "deterministic-linguistic-v1.0"

MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

CATEGORY_KEYWORDS: dict[str, set[str]] = {
    "payment_method": {"razorpay", "upi", "qr", "payment", "payments", "checkout", "kyc"},
    "demo_deadline": {"demo", "demo day"},
    "report_deadline": {"report", "ppt"},
    "hosting_platform": {"aws", "render", "railway", "hosting", "heroku", "vercel"},
    "database_choice": {"postgres", "postgresql", "sqlite", "firebase", "db"},
    "tech_stack": {"django", "react", "firebase", "fastapi", "flask", "node"},
    "alert_channel": {"twilio", "telegram", "sms", "whatsapp"},
    "broker_choice": {"mosquitto", "mqtt", "rabbitmq", "kafka"},
}

class ExtractedEventCandidate(BaseModel):
    message_id: str
    kind: str  # task | decision | milestone
    payload: dict[str, Any] = Field(default_factory=dict)

class ExtractionService:
    @staticmethod
    def _normalize_title(raw: str) -> str:
        t = raw.lower().strip()
        # Strip parentheticals & common Hindi/English filler suffixes
        t = re.sub(r"\([^)]*\)", "", t)
        t = re.sub(r"\b(feature|functionality|module|page|kaam|ka|ki|ke|pe|mein|se|between|buyer/seller|v1|v2)\b", " ", t)
        t = re.sub(r"[^a-z0-9/+ ]", " ", t)
        t = re.sub(r"\s+", " ", t).strip()
        # Unify close task stems (e.g. "listing" / "listings ui" -> "listings ui", "db schema" -> "db schema")
        if t.startswith("auth"):
            return "auth"
        if "listing" in t:
            return "listings ui"
        if "seller dashboard" in t or ("dashboard" in t and "chart" not in t):
            return "seller dashboard"
        if "schema" in t:
            return "db schema"
        if t in {"test", "tests", "unit test", "unit tests"}:
            return "tests"
        if "payment" in t or "razorpay" in t or "webhook" in t:
            return "payments"
        if "deploy" in t:
            return "deployment"
        if "report" in t or "ppt" in t:
            return "report/ppt"
        if "search" in t:
            return "search"
        if "chat" in t:
            return "chat"
        return t

    @staticmethod
    def _extract_date_phrase(text: str, msg_occurred_at: str) -> tuple[str | None, str | None, bool]:
        """Returns (raw_date_phrase, iso_date, is_ambiguous)."""
        year = datetime.now().year
        m_yr = re.match(r"^(\d{4})-", msg_occurred_at or "")
        if m_yr:
            year = int(m_yr.group(1))

        month_pat = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))
        m = re.search(rf"\b(\d{{1,2}})\s+({month_pat})\b", text, re.IGNORECASE)
        if m:
            day = int(m.group(1))
            mo = MONTH_MAP[m.group(2).lower()]
            try:
                iso = datetime(year, mo, day).strftime("%Y-%m-%d")
                return m.group(0), iso, False
            except ValueError:
                return m.group(0), None, True

        rel_m = re.search(r"\b(kal raat tak|kal tak|kal|tomorrow|this sunday|this saturday|next week|friday|saturday|sunday)\b", text, re.IGNORECASE)
        if rel_m:
            return rel_m.group(0), None, True

        return None, None, False

    @staticmethod
    def _infer_decision_topic(text: str) -> str:
        low = text.lower()
        for topic, kw_set in CATEGORY_KEYWORDS.items():
            if any(re.search(rf"\b{re.escape(kw)}\b", low) for kw in kw_set):
                return topic
        # Fallback: extract main capitalized or meaningful noun phrase
        words = [w for w in re.findall(r"[a-zA-Z0-9_]+", low) if len(w) > 3 and w not in {"final", "agreed", "decision", "decided", "scrap", "drop", "instead", "karte", "hain", "haan", "theek"}]
        return "_".join(words[:2]) if words else "general_decision"

    @staticmethod
    def _ensure_message_evidence(workspace_id: str, source_id: str, message_id: str, excerpt: str) -> str:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id FROM evidence_references WHERE workspace_id = ? AND message_id = ? LIMIT 1",
                (workspace_id, message_id)
            )
            row = cursor.fetchone()
            if row:
                return row["id"]
        ev = EvidenceRepository.create_evidence(
            workspace_id,
            EvidenceReferenceCreate(source_id=source_id, message_id=message_id, excerpt=excerpt)
        )
        return ev.id

    @staticmethod
    def _find_matching_task(workspace_id: str, norm_title: str) -> dict | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE workspace_id = ?", (workspace_id,))
            rows = cursor.fetchall()
        for r in rows:
            nt = r["normalized_title"]
            if nt == norm_title or (len(norm_title) >= 4 and (norm_title in nt or nt in norm_title)):
                return dict(r)
        return None

    @staticmethod
    def _find_active_decision_by_topic(workspace_id: str, topic: str) -> dict | None:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM decisions
                WHERE workspace_id = ? AND normalized_topic = ? AND current_status != 'superseded'
                ORDER BY occurred_at DESC LIMIT 1
                """,
                (workspace_id, topic.lower())
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    @classmethod
    def run_incremental(
        cls,
        workspace_id: str,
        source_id: str | None = None,
        reconcile: bool = False,
    ) -> ExtractionRunDetail:
        """
        Runs structured task, decision, entity, and milestone extraction incrementally
        on unprocessed messages in the workspace. Preserves user-confirmed items.
        """
        started_at = datetime.now(timezone.utc).isoformat()
        run_id = str(uuid.uuid4())
        unresolved: list[dict] = []
        items_extracted = 0

        with get_db() as conn:
            cursor = conn.cursor()
            # Determine target source_id for run log
            if source_id:
                target_source_id = source_id
            else:
                cursor.execute("SELECT id FROM sources WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 1", (workspace_id,))
                srow = cursor.fetchone()
                if not srow:
                    raise ValueError("No sources found in workspace to extract from.")
                target_source_id = srow["id"]

            if reconcile:
                cursor.execute("DELETE FROM extraction_processed_messages WHERE workspace_id = ?", (workspace_id,))

            # Fetch workspace participants dynamically
            cursor.execute(
                "SELECT DISTINCT sender FROM messages WHERE workspace_id = ? AND sender IS NOT NULL",
                (workspace_id,)
            )
            participants = [r["sender"] for r in cursor.fetchall()]

            # Fetch unprocessed active messages in chronological order
            src_filter = "AND m.source_id = ?" if source_id else ""
            params: list[Any] = [workspace_id, SCHEMA_VERSION, workspace_id]
            if source_id:
                params.append(source_id)

            cursor.execute(
                f"""
                SELECT m.id, m.source_id, m.source_version_id, m.sender, m.content,
                       m.occurred_at, m.line_start, m.is_system, m.is_deleted, m.is_media
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                LEFT JOIN extraction_processed_messages ep
                    ON ep.message_id = m.id AND ep.workspace_id = ? AND ep.schema_version = ?
                WHERE m.workspace_id = ?
                  {src_filter}
                  AND m.is_system = 0 AND m.is_deleted = 0 AND m.is_media = 0
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                  AND ep.message_id IS NULL
                ORDER BY m.occurred_at ASC, m.line_start ASC
                """,
                params
            )
            msgs = [dict(r) for r in cursor.fetchall()]

            cursor.execute(
                """
                INSERT INTO extraction_runs (
                    id, workspace_id, source_id, extraction_method, model_version,
                    schema_version, status, items_extracted, started_at
                ) VALUES (?, ?, ?, 'deterministic_rule', ?, ?, 'running', 0, ?)
                """,
                (run_id, workspace_id, target_source_id, EXTRACTION_MODEL_VERSION, SCHEMA_VERSION, started_at)
            )

        participant_map = {p.lower(): p for p in participants}

        try:
            # Track pending proposals waiting for acceptance in subsequent messages
            pending_proposals: dict[str, dict] = {}  # norm_title -> {task_id, proposed_owner, occurred_at}
            seen_senders: set[str] = set()
            processed_records: list[tuple[str, str, str, str, str]] = []
            task_cache: list | None = None

            def _get_tasks():
                nonlocal task_cache
                if task_cache is None:
                    task_cache = CanonicalRepository.list_tasks(workspace_id)
                return task_cache

            for idx, m in enumerate(msgs):
                msg_id = m["id"]
                src_id = m["source_id"]
                sender = m["sender"]
                content = m["content"].strip()
                occurred_at = m["occurred_at"] or started_at
                _cached_ev_id: str | None = None

                def _ev() -> str:
                    nonlocal _cached_ev_id
                    if _cached_ev_id is None:
                        _cached_ev_id = cls._ensure_message_evidence(workspace_id, src_id, msg_id, content)
                    return _cached_ev_id

                if sender and sender not in seen_senders:
                    seen_senders.add(sender)
                    CanonicalRepository.upsert_entity(workspace_id, sender, "person", _ev(), occurred_at)

                # --- A. Check multiline or comma-separated Task Split allocations ---
                split_body = re.sub(r"^(?:[A-Za-z ]*split|tasks?)\s*:\s*", "", content, flags=re.IGNORECASE)
                split_matches = re.findall(
                    r"(?:^|\n|,)\s*([A-Za-z][A-Za-z0-9_ ]{1,25}?)\s*-\s*([^\n,]+)",
                    split_body
                )
                handled_as_split = False
                if split_matches and any(k in content.lower() for k in ["task split", "split", "task:", "tasks:", "\n"]):
                    for raw_owner, raw_task_chunk in split_matches:
                        own_clean = raw_owner.strip()
                        own_low = own_clean.lower()
                        if own_low in {"main", "me", "i", "myself"}:
                            resolved_owner = sender
                        elif own_low in participant_map:
                            resolved_owner = participant_map[own_low]
                        else:
                            continue

                        handled_as_split = True
                        sub_tasks = re.split(r"\s*\+\s*|\s+and\s+|\s+aur\s+", raw_task_chunk.strip().rstrip("."))
                        for st in sub_tasks:
                            st_clean = st.strip()
                            if not st_clean:
                                continue
                            nt = cls._normalize_title(st_clean)
                            existing = cls._find_matching_task(workspace_id, nt)
                            CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                task_id=existing["id"] if existing else None,
                                event_type="ASSIGNED" if not existing else "REASSIGNED",
                                title=st_clean,
                                normalized_title=nt,
                                owner_name=resolved_owner,
                                status_value="assigned",
                                occurred_at=occurred_at,
                                source_id=src_id,
                                evidence_id=_ev(),
                            ))
                            items_extracted += 1
                            task_cache = None

                # --- B. Clause-by-clause Task, Ownership & Status Processing ---
                if not handled_as_split:
                    clauses = [c.strip() for c in re.split(r"\n|(?<=[.?!])\s+", content) if c.strip()]
                    for clause in clauses:
                        low = clause.lower()
                        date_raw, date_iso, is_date_ambig = cls._extract_date_phrase(clause, occurred_at)

                        # 1. Check acceptance of an earlier proposed task by the target participant
                        if sender and any(acc in low for acc in ["deal", "le leta hoon", "kar lunga", "i'll take", "i will take", "theek hai", "ok i will", "mere"]):
                            for p_norm, prop in list(pending_proposals.items()):
                                if prop["proposed_owner"] and prop["proposed_owner"].lower() == sender.lower():
                                    CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                        task_id=prop["task_id"],
                                        event_type="REASSIGNED" if prop["task_id"] else "ASSIGNED",
                                        title=prop["title"],
                                        normalized_title=p_norm,
                                        owner_name=sender,
                                        status_value="assigned",
                                        occurred_at=occurred_at,
                                        source_id=src_id,
                                        evidence_id=_ev(),
                                    ))
                                    items_extracted += 1
                                    task_cache = None
                                    del pending_proposals[p_norm]

                        # 2. Check explicit ownership handoffs / requests / refusals / unassigned
                        if any(u in low for u in ["koi nahi le raha", "abhi unassigned", "nobody has taken", "koi aur le lo", "unassigned hai"]):
                            for t_row in CanonicalRepository.list_tasks(workspace_id):
                                nt = t_row.normalized_title
                                if nt in low:
                                    CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                        task_id=t_row.id,
                                        event_type="UNASSIGNED",
                                        title=t_row.title,
                                        normalized_title=nt,
                                        owner_name=None,
                                        status_value="unassigned",
                                        occurred_at=occurred_at,
                                        source_id=src_id,
                                        evidence_id=_ev(),
                                    ))
                                    items_extracted += 1
                                    task_cache = None
                            m_un = re.search(r"([a-zA-Z0-9_-]{3,}(?:\s+[a-zA-Z0-9_-]{3,})?)\s+(?:abhi\s+)?unassigned", low)
                            if m_un:
                                cand_title = m_un.group(1).strip()
                                cand_norm = cls._normalize_title(cand_title)
                                if not cls._find_matching_task(workspace_id, cand_norm):
                                    CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                        event_type="UNASSIGNED",
                                        title=cand_title.title(),
                                        normalized_title=cand_norm,
                                        owner_name=None,
                                        status_value="unassigned",
                                        occurred_at=occurred_at,
                                        source_id=src_id,
                                        evidence_id=_ev(),
                                    ))
                                    items_extracted += 1
                                    task_cache = None

                        # Check proposed transfer or delegation
                        mentioned_people = [p for p_low, p in participant_map.items() if re.search(rf"\b{re.escape(p_low)}\b", low)]
                        if mentioned_people and (
                            "?" in clause
                            or any(rq in low for rq in ["le sakta", "kar sakti", "kar sakta", "can you", "you do ", "you take "])
                        ):
                            target_person = mentioned_people[0]
                            existing_matched = [t for t in _get_tasks() if t.normalized_title in low]
                            for t_row in existing_matched:
                                pending_proposals[t_row.normalized_title] = {
                                    "task_id": t_row.id,
                                    "title": t_row.title,
                                    "proposed_owner": target_person,
                                    "occurred_at": occurred_at,
                                }
                            m_do = re.search(r"(?:you do|you take|can you do|can you take)\s+(?:the\s+)?([^\?\!\.]+)", low)
                            if m_do:
                                rhs = re.sub(r"\bthen\b", "", m_do.group(1)).strip()
                                for sub_t in re.split(r"\s*\+\s*|\s+and\s+|\s+aur\s+", rhs):
                                    sub_clean = re.sub(r"^(?:the|a|an)\s+", "", sub_t.strip())
                                    if sub_clean and len(sub_clean) >= 3:
                                        nt = cls._normalize_title(sub_clean)
                                        ex = cls._find_matching_task(workspace_id, nt)
                                        pending_proposals[nt] = {
                                            "task_id": ex["id"] if ex else None,
                                            "title": ex["title"] if ex else sub_clean.title(),
                                            "proposed_owner": target_person,
                                            "occurred_at": occurred_at,
                                        }
                        elif any(sp in low for sp in ["someone should", "we should", "anybody want to", "koi karega"]):
                            m_prop = re.search(r"(?:someone should do|someone should take|we should build|we should add|someone should)\s+(?:the\s+)?([^\?\!\.]+)", low)
                            if m_prop:
                                prop_title = m_prop.group(1).strip()
                                nt = cls._normalize_title(prop_title)
                                if not cls._find_matching_task(workspace_id, nt):
                                    CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                        event_type="CREATED",
                                        title=prop_title.title(),
                                        normalized_title=nt,
                                        owner_name=None,
                                        status_value="proposed",
                                        occurred_at=occurred_at,
                                        source_id=src_id,
                                        evidence_id=_ev(),
                                    ))
                                    items_extracted += 1
                                    task_cache = None

                        # Explicit first-person claim
                        if sender and ("mere paas" in low or "i'll take" in low or "i will take" in low or "i'll handle" in low or "main kar lunga" in low):
                            matched_existing = [t for t in _get_tasks() if t.normalized_title in low]
                            for ex in matched_existing:
                                CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                    task_id=ex.id,
                                    event_type="REASSIGNED",
                                    title=ex.title,
                                    normalized_title=ex.normalized_title,
                                    owner_name=sender,
                                    status_value="assigned",
                                    occurred_at=occurred_at,
                                    source_id=src_id,
                                    evidence_id=_ev(),
                                ))
                                items_extracted += 1
                                task_cache = None
                            if not matched_existing:
                                m_take = re.search(r"(?:i'll take|i will take|i'll handle)\s+([^\.\!\?]+)", low)
                                if m_take:
                                    rhs = re.sub(r"\b(fully|completely|please)\b", "", m_take.group(1)).strip()
                                    for sub_t in re.split(r"\s*\+\s*|\s+and\s+|\s+aur\s+", rhs):
                                        sub_clean = sub_t.strip()
                                        if sub_clean and len(sub_clean) >= 3:
                                            nt = cls._normalize_title(sub_clean)
                                            ex = cls._find_matching_task(workspace_id, nt)
                                            CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                                task_id=ex["id"] if ex else None,
                                                event_type="REASSIGNED" if ex else "ASSIGNED",
                                                title=ex["title"] if ex else sub_clean.title(),
                                                normalized_title=nt,
                                                owner_name=sender,
                                                status_value="assigned",
                                                occurred_at=occurred_at,
                                                source_id=src_id,
                                                evidence_id=_ev(),
                                            ))
                                            items_extracted += 1
                                            task_cache = None

                        # 3. Check explicit status updates
                        matched_tasks = [
                            t for t in _get_tasks()
                            if t.normalized_title in low
                            or (t.normalized_title == "listings ui" and "listing" in low)
                            or (t.normalized_title == "db schema" and "schema" in low)
                            or (t.normalized_title == "deployment" and "deploy" in low)
                        ]
                        if not matched_tasks and ("now doing " in low or "working on " in low):
                            m_new = re.search(r"(?:now doing|working on)\s+([a-zA-Z0-9 _/-]+)", clause, re.IGNORECASE)
                            if m_new:
                                new_title = m_new.group(1).strip()
                                CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                    event_type="PROGRESS_UPDATED",
                                    title=new_title,
                                    normalized_title=cls._normalize_title(new_title),
                                    owner_name=sender,
                                    status_value="in_progress",
                                    occurred_at=occurred_at,
                                    source_id=src_id,
                                    evidence_id=_ev(),
                                ))
                                items_extracted += 1
                                task_cache = None

                        for t_row in matched_tasks:
                            if "?" in clause or any(d in low for d in ["koi aur le lo", "koi nahi le raha", "le sakta hai", "unassigned", "discuss karte", "dekhte hain"]):
                                continue
                            has_blocker = any(b in low for b in ["kyc", "billing card", "bill aa jata", "overloaded", "nahi ho paye", "nahi ho paaya", "blocked"])
                            has_pending = any(p in low for p in ["pending", "bacha hai", "baaki", "remains", "kar raha", "doing", " tak", "kal", "promise", "sunday", "targeting", "target", "%", "wip"])
                            has_complete = any(cm in low for cm in ["done", "merged", "finished", "completed", "khatam", "ho gaya", "ready"]) and not has_pending and not has_blocker

                            new_status = None
                            ev_type = "PROGRESS_UPDATED"
                            if has_blocker:
                                new_status = "blocked"
                                ev_type = "BLOCKED"
                            elif has_complete:
                                new_status = "completed"
                                ev_type = "COMPLETED"
                            elif "%" in low or "doing" in low or "kar raha" in low or "bacha" in low or "remains" in low:
                                new_status = "in_progress"
                            elif "pending" in low or "nahi ho paye" in low or "promise" in low or date_raw:
                                new_status = "completion_unconfirmed"

                            if new_status:
                                if (
                                    new_status == "completed"
                                    and t_row.current_status == "completed"
                                    and t_row.current_owner_name
                                    and sender
                                    and t_row.current_owner_name.lower() != sender.lower()
                                ):
                                    CanonicalRepository.mark_task_conflict(
                                        workspace_id,
                                        t_row.id,
                                        f"Conflicting completion claims between {t_row.current_owner_name} and {sender}."
                                    )
                                else:
                                    # Keep unassigned if task is unassigned unless explicitly claimed
                                    if t_row.current_status == "unassigned":
                                        owner_to_set = None
                                    else:
                                        owner_to_set = t_row.current_owner_name or sender

                                    CanonicalRepository.append_task_event(workspace_id, TaskEventCreate(
                                        task_id=t_row.id,
                                        event_type=ev_type,
                                        title=t_row.title,
                                        normalized_title=t_row.normalized_title,
                                        owner_name=owner_to_set,
                                        status_value=new_status,
                                        commitment_date=date_iso or date_raw,
                                        description=clause,
                                        occurred_at=occurred_at,
                                        source_id=src_id,
                                        evidence_id=_ev(),
                                    ))
                                    items_extracted += 1
                                    task_cache = None

                        # 5. Milestones with explicit dates
                        if date_raw and any(mk in low for mk in ["demo day", "report", "deploy", "meet", "deadline", "due"]):
                            m_title = "Demo Day" if "demo" in low else ("Report Submission" if "report" in low else ("Deployment" if "deploy" in low else "Team Meeting"))
                            m_status = "confirmed" if any(cm in low for cm in ["final", "confirmed", "typo"]) else "planned"
                            with get_db() as conn:
                                cur = conn.cursor()
                                cur.execute(
                                    """
                                    INSERT INTO milestones (
                                        id, workspace_id, title, target_date_raw, target_date_iso,
                                        status, occurred_at, recorded_at, valid_from, extraction_method,
                                        confidence, validation_state, is_user_confirmed, schema_version,
                                        source_id, evidence_id
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'deterministic_rule', 1.0, 'validated', 0, ?, ?, ?)
                                    """,
                                    (
                                        str(uuid.uuid4()), workspace_id, m_title, date_raw, date_iso,
                                        m_status, occurred_at, started_at, occurred_at, SCHEMA_VERSION,
                                        src_id, _ev()
                                    )
                                )
                            items_extracted += 1
                            task_cache = None

                # --- C. Message-Level Decisions & Reversals (avoiding intra-message fragment self-supersession) ---
                msg_low = content.lower()
                if "?" not in content:
                    has_concrete_topic = any(
                        any(re.search(rf"\b{re.escape(kw)}\b", msg_low) for kw in kw_set)
                        for kw_set in CATEGORY_KEYWORDS.values()
                    )
                    is_dec_confirmed = (
                        any(dc in msg_low for dc in ["final decision", "final.", "decided.", "decided,", "agreed.", "done.", "typo tha", "instead."])
                        or (re.search(r"\bfinal\b", msg_low) and has_concrete_topic)
                        or bool(
                            re.search(r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b", msg_low)
                            and any(k in msg_low for k in ["final", "confirmed", "mail aaya", "approved"])
                        )
                    )
                    is_dec_reversal = (
                        any(dr in msg_low for dr in ["scrap", "drop", "dropped", "typo", "instead"])
                        or bool(re.search(r"\b\d{1,2}\s+nahi\b|\bno\s+(?:gateway|provider|[a-z]+)\b", msg_low))
                    )
                    is_dec_proposal = any(dp in msg_low for dp in ["i say ", "use karte hain", "suggest", "rakhte hain"]) and not is_dec_confirmed

                    if is_dec_confirmed or is_dec_reversal:
                        topic = cls._infer_decision_topic(content)
                        prev_dec = cls._find_active_decision_by_topic(workspace_id, topic)
                        CanonicalRepository.append_decision_event(workspace_id, DecisionEventCreate(
                            event_type="SUPERSEDED" if prev_dec and is_dec_reversal else "CONFIRMED",
                            topic=topic,
                            decision_text=content,
                            proposed_by=sender,
                            confirmed_by=[sender] if sender else [],
                            status_value="confirmed",
                            supersedes_decision_id=prev_dec["id"] if prev_dec else None,
                            occurred_at=occurred_at,
                            source_id=src_id,
                            evidence_id=_ev(),
                        ))
                        items_extracted += 1
                        task_cache = None
                    elif is_dec_proposal and has_concrete_topic:
                        topic = cls._infer_decision_topic(content)
                        CanonicalRepository.append_decision_event(workspace_id, DecisionEventCreate(
                            event_type="PROPOSED",
                            topic=topic,
                            decision_text=content,
                            proposed_by=sender,
                            status_value="proposed",
                            occurred_at=occurred_at,
                            source_id=src_id,
                            evidence_id=_ev(),
                        ))
                        items_extracted += 1
                        task_cache = None

                # Stage processed message marker for single batched commit
                processed_records.append(
                    (workspace_id, msg_id, run_id, SCHEMA_VERSION, started_at)
                )

            finished_at = datetime.now(timezone.utc).isoformat()
            with get_db() as conn:
                cur = conn.cursor()
                if processed_records:
                    cur.executemany(
                        """
                        INSERT OR IGNORE INTO extraction_processed_messages (
                            workspace_id, message_id, extraction_run_id, schema_version, processed_at
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        processed_records,
                    )
                cur.execute(
                    """
                    UPDATE extraction_runs
                    SET status = 'completed', items_extracted = ?, unresolved_records_json = ?, finished_at = ?
                    WHERE id = ?
                    """,
                    (items_extracted, json.dumps(unresolved), finished_at, run_id)
                )

            workspace_cache.invalidate_workspace(workspace_id)
            telemetry.incr("extraction_count")
            return ExtractionRunDetail(
                id=run_id,
                workspace_id=workspace_id,
                source_id=target_source_id,
                extraction_method="deterministic_rule",
                model_version=EXTRACTION_MODEL_VERSION,
                schema_version=SCHEMA_VERSION,
                status="completed",
                items_extracted=items_extracted,
                unresolved_records=unresolved,
                started_at=started_at,
                finished_at=finished_at
            )

        except Exception as e:
            failed_at = datetime.now(timezone.utc).isoformat()
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE extraction_runs SET status = 'failed', error_message = ?, finished_at = ? WHERE id = ?",
                    (str(e), failed_at, run_id)
                )
            raise

    @staticmethod
    def get_owner_summaries(workspace_id: str) -> list[dict]:
        tasks = CanonicalRepository.list_tasks(workspace_id)
        by_owner: dict[str, list] = {}
        for t in tasks:
            owner = t.current_owner_name or "Unassigned"
            by_owner.setdefault(owner, []).append(t)

        summaries = []
        for owner, tlist in sorted(by_owner.items()):
            summaries.append({
                "owner_name": owner,
                "assigned_tasks": tlist,
                "completed_count": sum(1 for t in tlist if t.current_status == "completed"),
                "in_progress_count": sum(1 for t in tlist if t.current_status in ["in_progress", "assigned"]),
                "unconfirmed_count": sum(1 for t in tlist if t.current_status == "completion_unconfirmed"),
                "blocked_count": sum(1 for t in tlist if t.current_status == "blocked"),
            })
        return summaries

    @staticmethod
    def get_unresolved_items(workspace_id: str) -> dict:
        tasks = CanonicalRepository.list_tasks(workspace_id)
        decisions = CanonicalRepository.list_decisions(workspace_id)

        return {
            "workspace_id": workspace_id,
            "unassigned_tasks": [t for t in tasks if t.current_status == "unassigned" or not t.current_owner_name],
            "proposed_tasks": [t for t in tasks if t.current_status == "proposed"],
            "unconfirmed_completions": [t for t in tasks if t.current_status == "completion_unconfirmed"],
            "conflicting_tasks": [t for t in tasks if t.has_conflict or t.current_status == "conflicting"],
            "unresolved_decisions": [d for d in decisions if d.current_status in ["proposed", "discussing", "conflicting"]],
            "unresolved_extraction_notes": [],
        }

    @staticmethod
    def list_extraction_runs(workspace_id: str) -> list[ExtractionRunDetail]:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM extraction_runs WHERE workspace_id = ? ORDER BY started_at DESC",
                (workspace_id,)
            )
            rows = cursor.fetchall()
        return [
            ExtractionRunDetail(
                id=r["id"],
                workspace_id=r["workspace_id"],
                source_id=r["source_id"],
                source_version_id=r["source_version_id"],
                extraction_method=r["extraction_method"],
                model_version=r["model_version"],
                schema_version=r["schema_version"],
                status=r["status"],
                items_extracted=r["items_extracted"],
                unresolved_records=json.loads(r["unresolved_records_json"]) if "unresolved_records_json" in r.keys() else [],
                error_message=r["error_message"],
                started_at=r["started_at"],
                finished_at=r["finished_at"],
            )
            for r in rows
        ]
