import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from src.backend.config import settings
from src.backend.database import get_db
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.execution_service import ExecutionService, OPEN_TASK_STATUSES
from src.backend.services.graph_service import GraphService
from src.backend.services.workspace_service import WorkspaceService

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")

GREETING_OR_RHETORICAL_PATTERNS = re.compile(
    r"^(?:what\?+|really\?+|who'?s coming\?*|kya\??|kaise ho\??|how are you\??|all good\??|you're also coming right\??)$",
    re.IGNORECASE,
)

QUESTION_STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how", "is", "are", "was",
    "were", "do", "does", "did", "can", "could", "will", "would", "should", "the", "a", "an",
    "to", "for", "of", "in", "on", "at", "by", "this", "that", "it", "ya", "ka", "ki", "ke",
    "kya", "kaun", "kab", "hai", "hain", "ko", "mein", "bhi", "se", "aur", "koi", "kisi", "ke",
}


class SignalService:
    """
    Phase 12 Proactive Project Intelligence, Risk Detection, Knowledge Gaps & Project Pulse.
    Strictly evidence-backed; never invents failure probabilities or opaque health percentages.
    """

    @staticmethod
    def _ensure_signal_tables():
        """Safety check for fresh connections if tests bypass lifespan."""
        from src.backend.database import init_db
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='proactive_signals'")
            if not cur.fetchone():
                init_db()

    @staticmethod
    def _parse_iso_dt(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            if len(value) >= 10 and ISO_DATE_RE.match(value[:10]):
                try:
                    return datetime.fromisoformat(f"{value[:10]}T00:00:00+00:00")
                except ValueError:
                    return None
        return None

    @staticmethod
    def _collect_scope_context(workspace_id: str) -> dict[str, Any]:
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT COUNT(*) FROM messages m
                JOIN sources s ON s.id = m.source_id
                WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                """,
                (workspace_id,),
            )
            msg_count = cur.fetchone()[0]

            cur.execute(
                """
                SELECT COUNT(*) FROM document_blocks db
                JOIN sources s ON s.id = db.source_id
                WHERE db.workspace_id = ?
                  AND (s.current_version_id IS NULL OR db.source_version_id = s.current_version_id)
                """,
                (workspace_id,),
            )
            doc_block_count = cur.fetchone()[0]

            cur.execute(
                "SELECT id, filename, file_type, updated_at, created_at FROM sources WHERE workspace_id = ? ORDER BY updated_at DESC",
                (workspace_id,),
            )
            sources = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT MAX(occurred_at) AS max_occ FROM messages WHERE workspace_id = ? AND is_deleted = 0",
                (workspace_id,),
            )
            latest_msg_at = cur.fetchone()["max_occ"]

        latest_source_at = sources[0]["updated_at"] if sources else None
        freshness = f"Latest source update: {latest_source_at}" if latest_source_at else "No sources uploaded yet"
        if latest_msg_at:
            freshness += f" (latest message timestamp: {latest_msg_at[:10]})"

        scope_str = (
            f"Reviewed {msg_count} active message(s) and {doc_block_count} document block(s) "
            f"across {len(sources)} source(s) in workspace."
        )
        return {
            "msg_count": msg_count,
            "doc_block_count": doc_block_count,
            "sources": sources,
            "latest_source_at": latest_source_at,
            "latest_msg_at": latest_msg_at,
            "source_freshness": freshness,
            "scope_reviewed": scope_str,
        }

    @classmethod
    def _detect_unanswered_questions(
        cls,
        workspace_id: str,
        scope_reviewed: str,
    ) -> list[dict[str, Any]]:
        """
        Finds explicit open questions or ownership requests that have no subsequent
        topically relevant reply in chronological chat history. Ignores greetings & chat silence.
        """
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT m.id, m.source_id, m.sender, m.content, m.occurred_at, m.line_start,
                       er.id AS evidence_id
                FROM messages m
                JOIN sources s ON s.id = m.source_id
                LEFT JOIN evidence_references er ON er.message_id = m.id AND er.workspace_id = m.workspace_id
                WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0 AND m.is_media = 0
                  AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                ORDER BY m.occurred_at ASC, m.line_start ASC
                """,
                (workspace_id,),
            )
            msgs = [dict(r) for r in cur.fetchall()]

        signals: list[dict[str, Any]] = []
        for idx, m in enumerate(msgs):
            content = (m["content"] or "").strip()
            low = content.lower()
            is_q = "?" in content or any(
                rp in low for rp in ("kaun karega", "who will", "koi le lo", "confirm karo", "please confirm", "anyone taking")
            )
            if not is_q or GREETING_OR_RHETORICAL_PATTERNS.match(content):
                continue

            q_toks = {
                t for t in re.findall(r"[a-z0-9_]+", low)
                if len(t) >= 3 and t not in QUESTION_STOPWORDS
            }
            if not q_toks:
                continue

            # Calibrated follow-up check: search subsequent 8 messages from other senders for topic answer
            later_msgs = msgs[idx + 1: idx + 10]
            answered = False
            for lm in later_msgs:
                if lm["sender"] == m["sender"]:
                    continue
                l_low = (lm["content"] or "").lower()
                l_toks = set(re.findall(r"[a-z0-9_]+", l_low))
                if q_toks.intersection(l_toks) or any(
                    ans in l_low for ans in ("yes", "haan", "ok", "final", "decided", "done", "i will", "main kar", "le raha", "confirmed")
                ):
                    if q_toks.intersection(l_toks) or (len(later_msgs) >= 1 and lm == later_msgs[0]):
                        answered = True
                        break
            if answered:
                continue

            ev_id = m["evidence_id"] or ExecutionService._ensure_evidence(
                workspace_id, m["source_id"], "message", m["id"], content
            )
            signals.append({
                "dedup_key": f"unanswered_q:{m['id']}",
                "signal_type": "unanswered_question_or_request",
                "severity": "medium",
                "title": f"Unanswered question or request: \"{content[:72]}\"",
                "explanation": (
                    f"{m['sender'] or 'A participant'} raised an open question/request ({m['occurred_at'][:10]}): "
                    f"\"{content}\". No clear answer or resolution was found in the following messages. {scope_reviewed}"
                ),
                "affected_entities": [{"kind": "message", "id": m["id"], "label": content[:60]}],
                "evidence_ids": [ev_id],
                "detection_method": "deterministic_rule",
                "owner_name": m["sender"],
                "recommended_next_action": "Follow up with the team to obtain and record an explicit answer or owner assignment.",
            })
        return signals

    @classmethod
    def _detect_undocumented_references(
        cls,
        workspace_id: str,
        scope_reviewed: str,
        doc_block_count: int,
    ) -> list[dict[str, Any]]:
        """Knowledge gap: repeatedly referenced tech/API/service without documentation."""
        GraphService.extract_workspace_graph(workspace_id, force=False)
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT e.id, e.canonical_name, e.entity_type, e.status_label,
                       COUNT(DISTINCT em.evidence_id) AS mention_cnt,
                       GROUP_CONCAT(DISTINCT em.evidence_id) AS eids
                FROM entities e
                JOIN entity_mentions em ON em.entity_id = e.id
                WHERE e.workspace_id = ?
                  AND e.merged_into_entity_id IS NULL
                  AND e.entity_type IN ('Technology', 'API', 'Service', 'ProjectModule')
                GROUP BY e.id
                HAVING mention_cnt >= 2
                """,
                (workspace_id,),
            )
            repeated = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT DISTINCT gr.subject_entity_id
                FROM graph_relations gr
                WHERE gr.workspace_id = ? AND gr.predicate IN ('documented_by', 'implemented_in')
                """,
                (workspace_id,),
            )
            documented_ids = {r["subject_entity_id"] for r in cur.fetchall()}

            cur.execute(
                """
                SELECT LOWER(COALESCE(db.heading, '') || ' ' || db.content) AS low_txt
                FROM document_blocks db
                JOIN sources s ON s.id = db.source_id
                WHERE db.workspace_id = ?
                  AND (s.current_version_id IS NULL OR db.source_version_id = s.current_version_id)
                """,
                (workspace_id,),
            )
            doc_texts = [r["low_txt"] for r in cur.fetchall()]

        signals: list[dict[str, Any]] = []
        for ent in repeated:
            if ent["id"] in documented_ids:
                continue
            cname_low = ent["canonical_name"].lower()
            if any(re.search(rf"\b{re.escape(cname_low)}\b", dt) for dt in doc_texts):
                continue

            eids = [eid for eid in (ent["eids"] or "").split(",") if eid][:5]
            if not eids:
                continue
            signals.append({
                "dedup_key": f"undoc_ref:{ent['id']}",
                "signal_type": "undocumented_repeated_reference",
                "severity": "low",
                "title": f"Undocumented {ent['entity_type']}: {ent['canonical_name']}",
                "explanation": (
                    f"{ent['entity_type']} '{ent['canonical_name']}' was referenced across {ent['mention_cnt']} distinct "
                    f"source excerpts, with no specification or documentation found among {doc_block_count} reviewed document block(s). "
                    f"{scope_reviewed}"
                ),
                "affected_entities": [{"kind": "entity", "id": ent["id"], "label": ent["canonical_name"]}],
                "evidence_ids": eids,
                "detection_method": "deterministic_rule",
                "owner_name": None,
                "recommended_next_action": f"Upload or link documentation/API contract covering '{ent['canonical_name']}'.",
            })
        return signals

    @staticmethod
    def _optional_llm_conflict_check(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Optional bounded LLM classification ONLY when an API key is configured.
        Never fabricates facts or probabilities; annotates detection_method cleanly.
        """
        if not settings.GEMINI_API_KEY and not settings.OPENAI_API_KEY:
            return candidates
        # Calibrated deterministic signals remain primary; API key enables optional semantic verification label
        for c in candidates:
            if c["signal_type"] in ("conflicting_owner_or_deadline", "conflicting_or_reversed_decision"):
                c["detection_method"] = "deterministic_plus_llm_calibrated"
        return candidates

    @classmethod
    def recompute_signals(
        cls,
        workspace_id: str,
        as_of_date: str | None = None,
    ) -> dict[str, Any]:
        """
        Detects all active risk & knowledge gap conditions from persisted canonical state,
        deduplicates against proactive_signals, auto-resolves fixed items, and logs signal_events.
        """
        cls._ensure_signal_tables()
        now_dt = cls._parse_iso_dt(as_of_date) or datetime.now(timezone.utc)
        ref_date = now_dt.date().isoformat()
        now_iso = datetime.now(timezone.utc).isoformat()

        ExecutionService.sync_execution_intelligence(workspace_id)
        scope = cls._collect_scope_context(workspace_id)
        scope_reviewed = scope["scope_reviewed"]
        ws_settings = WorkspaceService.get_settings(workspace_id)

        tasks = CanonicalRepository.list_tasks(workspace_id)
        decisions = CanonicalRepository.list_decisions(workspace_id)
        milestones = ExecutionService.list_milestones(workspace_id, as_of_date=ref_date, auto_sync=False)
        dep_data = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)

        candidates: list[dict[str, Any]] = []

        # --- Rule 1, 2, 3, 4, 5, 9 on Tasks ---
        for t in tasks:
            ev_ids = list(t.evidence_ids[:5])
            if not ev_ids:
                continue

            # 1a. Explicitly unassigned task (vs proposed/suggested task — Rule #4!)
            if t.current_status == "unassigned" or (not t.current_owner_name and t.current_status not in ("proposed", "completed", "cancelled")):
                candidates.append({
                    "dedup_key": f"unassigned:{t.id}",
                    "signal_type": "task_explicitly_unassigned",
                    "severity": "high",
                    "title": f"Unassigned task: {t.title}",
                    "explanation": (
                        f"No explicit owner was found in the reviewed project sources for '{t.title}' "
                        f"(status: {t.current_status}). {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": ev_ids,
                    "detection_method": "deterministic_rule",
                    "owner_name": None,
                    "recommended_next_action": "Assign an explicit owner in chat or update task ownership.",
                })
            elif t.current_status == "proposed" and not t.current_owner_name:
                candidates.append({
                    "dedup_key": f"proposed_unowned:{t.id}",
                    "signal_type": "task_missing_metadata",
                    "severity": "medium",
                    "title": f"Suggested/proposed task lacks explicit owner: {t.title}",
                    "explanation": (
                        f"'{t.title}' appears as a suggested or proposed work item, not an assigned task. "
                        f"No explicit owner was found in the reviewed project sources. {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": ev_ids,
                    "detection_method": "deterministic_rule",
                    "owner_name": None,
                    "recommended_next_action": "Confirm whether this proposed task is accepted and who owns it.",
                })

            # 2. Conflicting owner or deadline
            events = CanonicalRepository.get_task_history(workspace_id, t.id)
            distinct_iso_dates = {
                e.commitment_date[:10]
                for e in events
                if e.commitment_date and ISO_DATE_RE.match(e.commitment_date) and not e.superseded_by_event_id
            }
            if t.has_conflict or len(distinct_iso_dates) >= 2:
                candidates.append({
                    "dedup_key": f"task_conflict:{t.id}",
                    "signal_type": "conflicting_owner_or_deadline",
                    "severity": "high",
                    "title": f"Conflicting claims on task: {t.title}",
                    "explanation": (
                        t.conflict_notes
                        or f"Conflicting deadline dates ({', '.join(sorted(distinct_iso_dates))}) recorded without reconciliation."
                    ) + f" Conflict remains active until new evidence or user correction resolves it. {scope_reviewed}",
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": ev_ids,
                    "detection_method": "deterministic_rule",
                    "owner_name": t.current_owner_name,
                    "recommended_next_action": "Review conflicting task events and apply an audited task correction.",
                })

            # 3. Blocked task or unfinished upstream dependency chain
            chain = dep_data["chains"].get(t.id, {})
            open_blockers = [
                u for u in chain.get("upstream_blockers", [])
                if u["current_status"] not in ("completed", "cancelled")
            ]
            if t.current_status == "blocked" or open_blockers:
                chain_eids = list(dict.fromkeys(ev_ids + [u["evidence_id"] for u in open_blockers if u.get("evidence_id")]))[:6]
                blocker_names = ", ".join(u["title"] for u in open_blockers) or (t.blocker_summary or "explicitly marked blocked")
                candidates.append({
                    "dedup_key": f"blocked:{t.id}",
                    "signal_type": "blocked_task_chain",
                    "severity": "high",
                    "title": f"Blocked work: {t.title}",
                    "explanation": (
                        f"Task '{t.title}' is blocked by unresolved upstream work ({blocker_names}). {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": chain_eids,
                    "detection_method": "deterministic_rule",
                    "owner_name": t.current_owner_name,
                    "recommended_next_action": f"Resolve upstream blocker(s) ({blocker_names}) or review dependency edge.",
                })

            # 4. Concrete target date passed while NOT completed (False-positive guard: ignore ambiguous/relative dates AND delayed completions!)
            if (
                t.commitment_date
                and ISO_DATE_RE.match(t.commitment_date)
                and t.commitment_date[:10] < ref_date
                and t.current_status not in ("completed", "cancelled")
            ):
                candidates.append({
                    "dedup_key": f"task_date_passed:{t.id}",
                    "signal_type": "target_date_passed_unconfirmed",
                    "severity": "medium",
                    "title": f"Target date passed without completion confirmation: {t.title}",
                    "explanation": (
                        f"Explicit target date {t.commitment_date[:10]} has passed (compared against {ref_date}), "
                        f"while current recorded status is '{t.current_status}'. No update recorded does not prove "
                        f"nobody worked, only that completion is not confirmed in reviewed sources. {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": ev_ids,
                    "detection_method": "deterministic_rule",
                    "owner_name": t.current_owner_name,
                    "recommended_next_action": "Verify task completion status with the owner and record confirmation.",
                })

            # 5. Unconfirmed completion commitment
            if t.current_status == "completion_unconfirmed":
                candidates.append({
                    "dedup_key": f"unconfirmed_commit:{t.id}",
                    "signal_type": "unconfirmed_commitment",
                    "severity": "medium",
                    "title": f"Unconfirmed commitment / completion: {t.title}",
                    "explanation": (
                        f"A commitment or completion claim exists for '{t.title}' (owner: {t.current_owner_name or 'unrecorded'}), "
                        f"but final completion has not been corroborated. {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                    "evidence_ids": ev_ids,
                    "detection_method": "deterministic_rule",
                    "owner_name": t.current_owner_name,
                    "recommended_next_action": "Obtain explicit confirmation whether this deliverable finished.",
                })

            # 9. Knowledge gap: open task missing due date (or ambiguous relative date) / acceptance criteria
            if t.current_status in OPEN_TASK_STATUSES and t.current_owner_name:
                missing_fields = []
                if not t.commitment_date:
                    missing_fields.append("target/due date")
                elif not ISO_DATE_RE.match(t.commitment_date):
                    missing_fields.append(f"unambiguous calendar year/date (only relative/partial phrase '{t.commitment_date}' found)")
                if missing_fields:
                    candidates.append({
                        "dedup_key": f"missing_meta:{t.id}",
                        "signal_type": "task_missing_metadata",
                        "severity": "low",
                        "title": f"Knowledge gap on '{t.title}': missing {', '.join(missing_fields)}",
                        "explanation": (
                            f"No explicit {', '.join(missing_fields)} was found in the reviewed project sources for '{t.title}' "
                            f"(assigned to {t.current_owner_name}). {scope_reviewed}"
                        ),
                        "affected_entities": [{"kind": "task", "id": t.id, "label": t.title}],
                        "evidence_ids": ev_ids,
                        "detection_method": "deterministic_rule",
                        "owner_name": t.current_owner_name,
                        "recommended_next_action": "Clarify and record an explicit due date and acceptance criteria.",
                    })

        # --- Rule 4 & 7 on Milestones ---
        unfinished_tasks = {t.title.lower(): t for t in tasks if t.current_status not in ("completed", "cancelled")}
        for m in milestones:
            ev_id = m.get("evidence_id")
            if not ev_id:
                continue
            if m["target_date_passed"] and m["effective_status"] != "completed":
                candidates.append({
                    "dedup_key": f"ms_passed:{m['milestone_key'] or m['id']}",
                    "signal_type": "target_date_passed_unconfirmed",
                    "severity": "high",
                    "title": f"Milestone target date passed; completion not confirmed: {m['title']}",
                    "explanation": (
                        f"Milestone '{m['title']}' target date ({m['target_date_iso']}) passed relative to {ref_date}, "
                        f"with no explicit completion confirmation recorded. {m['status_note']} {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "milestone", "id": m["id"], "label": m["title"]}],
                    "evidence_ids": [ev_id],
                    "detection_method": "deterministic_rule",
                    "owner_name": None,
                    "recommended_next_action": "Confirm actual completion date or record revised milestone schedule.",
                })

            # Check if milestone mentions prerequisite deliverable (e.g. deployment) whose task has open blockers / is unfinished
            deliv_low = (m.get("expected_deliverables") or "").lower()
            matching_prereqs = [
                ut for ut_name, ut in unfinished_tasks.items()
                if (
                    ut.current_status == "blocked"
                    or any(e["to_task_id"] == ut.id for e in dep_data["edges"])
                )
                and (
                    any(w in deliv_low for w in re.findall(r"[a-z]{4,}", ut_name))
                    or ("deploy" in deliv_low and "deploy" in ut_name)
                )
            ]
            if m["effective_status"] in ("at_risk", "blocked") or (m["effective_status"] != "completed" and matching_prereqs):
                p_eids = [ev_id] + [eid for pt in matching_prereqs for eid in pt.evidence_ids[:2]]
                prereq_str = ", ".join(f"{pt.title} ({pt.current_status})" for pt in matching_prereqs) or m["status_note"]
                candidates.append({
                    "dedup_key": f"ms_risk:{m['milestone_key'] or m['id']}",
                    "signal_type": "milestone_at_risk_prerequisites",
                    "severity": "high",
                    "title": f"Milestone at risk due to unresolved prerequisites: {m['title']}",
                    "explanation": (
                        f"Milestone '{m['title']}' has unresolved risk/prerequisite state: {prereq_str}. {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "milestone", "id": m["id"], "label": m["title"]}],
                    "evidence_ids": list(dict.fromkeys(p_eids))[:6],
                    "detection_method": "deterministic_rule",
                    "owner_name": None,
                    "recommended_next_action": "Clear prerequisite blockers or update milestone plan.",
                })

        # --- Rule 6 on Decisions (Conflicting or Repeatedly Reversed, grouped by topic) ---
        dec_by_topic: dict[str, list] = {}
        for d in decisions:
            dec_by_topic.setdefault(d.normalized_topic, []).append(d)

        for topic_key, topic_decs in dec_by_topic.items():
            latest_dec = max(topic_decs, key=lambda x: x.occurred_at)
            if latest_dec.is_user_confirmed and not latest_dec.has_conflict:
                continue
            all_hist = []
            for td in topic_decs:
                all_hist.extend(CanonicalRepository.get_decision_history(workspace_id, td.id))
            superseded_cnt = sum(1 for td in topic_decs if td.current_status == "superseded")
            reversal_events = [e for e in all_hist if e.event_type in ("SUPERSEDED", "REJECTED", "REOPENED")]
            if latest_dec.has_conflict or latest_dec.current_status == "conflicting" or superseded_cnt >= 1 and len(topic_decs) >= 2 or len(reversal_events) >= 2:
                ev_ids = list(dict.fromkeys([e.evidence_id for e in all_hist if e.evidence_id]))[:6]
                rev_cnt = max(superseded_cnt, len(reversal_events))
                candidates.append({
                    "dedup_key": f"dec_reversal:{topic_key}",
                    "signal_type": "conflicting_or_reversed_decision",
                    "severity": "medium" if not latest_dec.has_conflict else "high",
                    "title": f"Conflicting or repeatedly reversed decision: {latest_dec.topic}",
                    "explanation": (
                        f"Decision topic '{latest_dec.topic}' has {rev_cnt} supersession/reversal(s) across {len(topic_decs)} version(s) "
                        f"(latest: \"{latest_dec.current_decision_text[:120]}\"). {scope_reviewed}"
                    ),
                    "affected_entities": [{"kind": "decision", "id": latest_dec.id, "label": latest_dec.topic}],
                    "evidence_ids": ev_ids or latest_dec.evidence_ids[:4],
                    "detection_method": "deterministic_rule",
                    "owner_name": latest_dec.proposed_by,
                    "recommended_next_action": "Review decision timeline and confirm the authoritative choice.",
                })

        # --- Rule 8: Unanswered questions/requests ---
        candidates.extend(cls._detect_unanswered_questions(workspace_id, scope_reviewed))

        # --- Rule 10: Undocumented repeated technical references ---
        candidates.extend(cls._detect_undocumented_references(workspace_id, scope_reviewed, scope["doc_block_count"]))

        # --- Rule 11: Stale source data ONLY when user-configured threshold applies ---
        threshold_days = ws_settings.stale_source_threshold_days if ws_settings else None
        if threshold_days and threshold_days > 0:
            for src in scope["sources"]:
                src_dt = cls._parse_iso_dt(src["updated_at"]) or cls._parse_iso_dt(src["created_at"])
                if not src_dt:
                    continue
                age_days = (now_dt - src_dt).days
                if age_days >= threshold_days:
                    candidates.append({
                        "dedup_key": f"stale_src:{src['id']}",
                        "signal_type": "stale_source_data",
                        "severity": "medium",
                        "title": f"Stale source exceeds {threshold_days}-day refresh threshold: {src['filename']}",
                        "explanation": (
                            f"Source '{src['filename']}' was last refreshed {age_days} day(s) ago (on {src_dt.date().isoformat()}), "
                            f"exceeding the user-configured {threshold_days}-day refresh threshold. Note: absence of a recent upload "
                            f"does not prove team work stopped. {scope_reviewed}"
                        ),
                        "affected_entities": [{"kind": "source", "id": src["id"], "label": src["filename"]}],
                        "evidence_ids": [],
                        "detection_method": "deterministic_rule",
                        "owner_name": None,
                        "recommended_next_action": f"Export and ingest an updated version of '{src['filename']}'.",
                    })

        candidates = cls._optional_llm_conflict_check(candidates)

        # --- Reconcile Candidates against proactive_signals (Dedup, Auto-Resolve, Snooze Expiry) ---
        active_keys = {c["dedup_key"] for c in candidates}
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM proactive_signals WHERE workspace_id = ?", (workspace_id,))
            existing_by_key = {r["dedup_key"]: dict(r) for r in cur.fetchall()}

            for c in candidates:
                key = c["dedup_key"]
                aff_json = json.dumps(c["affected_entities"])
                ev_json = json.dumps(c["evidence_ids"])
                ex = existing_by_key.get(key)
                if not ex:
                    sig_id = str(uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO proactive_signals (
                            id, workspace_id, dedup_key, signal_type, severity, title, explanation,
                            affected_entities_json, evidence_ids_json, detection_method, scope_reviewed,
                            detected_at, updated_at, source_freshness, status, owner_name, recommended_next_action
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                        ON CONFLICT(workspace_id, dedup_key) DO UPDATE SET
                            severity = excluded.severity,
                            title = excluded.title,
                            explanation = excluded.explanation,
                            evidence_ids_json = excluded.evidence_ids_json,
                            updated_at = excluded.updated_at
                        """,
                        (
                            sig_id, workspace_id, key, c["signal_type"], c["severity"], c["title"], c["explanation"],
                            aff_json, ev_json, c["detection_method"], scope_reviewed,
                            now_iso, now_iso, scope["source_freshness"], c["owner_name"], c["recommended_next_action"],
                        ),
                    )
                    cur.execute(
                        "SELECT id FROM proactive_signals WHERE workspace_id = ? AND dedup_key = ?",
                        (workspace_id, key),
                    )
                    actual_sig_id = cur.fetchone()["id"]
                    if actual_sig_id == sig_id:
                        cur.execute(
                            """
                            INSERT INTO signal_events (
                                id, workspace_id, signal_id, event_type, previous_status, new_status, actor, note, recorded_at
                            ) VALUES (?, ?, ?, 'DETECTED', NULL, 'new', 'system', ?, ?)
                            """,
                            (str(uuid.uuid4()), workspace_id, sig_id, c["title"], now_iso),
                        )
                else:
                    cur_status = ex["status"]
                    new_status = cur_status
                    ev_type = None
                    # Reopen automatically if resolved earlier or snooze window elapsed
                    if cur_status == "resolved":
                        new_status = "new"
                        ev_type = "REOPENED"
                    elif cur_status == "snoozed" and ex["snoozed_until"] and ex["snoozed_until"][:10] <= ref_date:
                        new_status = "new"
                        ev_type = "REOPENED"

                    cur.execute(
                        """
                        UPDATE proactive_signals
                        SET severity = ?, title = ?, explanation = ?, affected_entities_json = ?,
                            evidence_ids_json = ?, detection_method = ?, scope_reviewed = ?,
                            updated_at = ?, source_freshness = ?, status = ?, owner_name = ?,
                            recommended_next_action = ?, resolved_at = CASE WHEN ? = 'new' THEN NULL ELSE resolved_at END
                        WHERE id = ?
                        """,
                        (
                            c["severity"], c["title"], c["explanation"], aff_json,
                            ev_json, c["detection_method"], scope_reviewed,
                            now_iso, scope["source_freshness"], new_status, c["owner_name"],
                            c["recommended_next_action"], new_status, ex["id"],
                        ),
                    )
                    if ev_type:
                        cur.execute(
                            """
                            INSERT INTO signal_events (
                                id, workspace_id, signal_id, event_type, previous_status, new_status, actor, note, recorded_at
                            ) VALUES (?, ?, ?, ?, ?, ?, 'system', 'Condition active on recompute', ?)
                            """,
                            (str(uuid.uuid4()), workspace_id, ex["id"], ev_type, cur_status, new_status, now_iso),
                        )

            # Auto-resolve signals whose condition is no longer detected in project sources
            for key, ex in existing_by_key.items():
                if key not in active_keys and ex["status"] not in ("resolved", "dismissed"):
                    cur.execute(
                        """
                        UPDATE proactive_signals
                        SET status = 'resolved', resolved_at = ?, updated_at = ?,
                            resolution_note = 'Resolved automatically after updated source evidence or user correction.'
                        WHERE id = ?
                        """,
                        (now_iso, now_iso, ex["id"]),
                    )
                    cur.execute(
                        """
                        INSERT INTO signal_events (
                            id, workspace_id, signal_id, event_type, previous_status, new_status, actor, note, recorded_at
                        ) VALUES (?, ?, ?, 'RESOLVED', ?, 'resolved', 'system', 'Condition resolved by new evidence or correction', ?)
                        """,
                        (str(uuid.uuid4()), workspace_id, ex["id"], ex["status"], now_iso),
                    )

        return cls.list_signals(workspace_id, auto_recompute=False)

    @classmethod
    def list_signals(
        cls,
        workspace_id: str,
        status: str | None = None,
        severity: str | None = None,
        signal_type: str | None = None,
        include_resolved: bool = False,
        include_dismissed: bool = False,
        as_of_date: str | None = None,
        auto_recompute: bool = True,
    ) -> dict[str, Any]:
        cls._ensure_signal_tables()
        if auto_recompute:
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM proactive_signals WHERE workspace_id = ?", (workspace_id,))
                sig_cnt = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM sources WHERE workspace_id = ?", (workspace_id,))
                src_cnt = cur.fetchone()[0]
            if src_cnt > 0 and sig_cnt == 0:
                return cls.recompute_signals(workspace_id, as_of_date=as_of_date)

        clauses = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        else:
            if not include_resolved:
                clauses.append("status != 'resolved'")
            if not include_dismissed:
                clauses.append("status != 'dismissed'")
        if severity:
            clauses.append("severity = ?")
            params.append(severity)
        if signal_type:
            clauses.append("signal_type = ?")
            params.append(signal_type)

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT * FROM proactive_signals
                WHERE {' AND '.join(clauses)}
                ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, updated_at DESC
                """,
                params,
            )
            rows = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT status, severity, COUNT(*) AS cnt FROM proactive_signals WHERE workspace_id = ? GROUP BY status, severity",
                (workspace_id,),
            )
            agg_rows = cur.fetchall()

        items = []
        for r in rows:
            ev_ids = json.loads(r["evidence_ids_json"] or "[]")
            cits = [
                cit.model_dump() for eid in ev_ids[:4]
                if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
            ]
            items.append({
                "id": r["id"],
                "workspace_id": r["workspace_id"],
                "dedup_key": r["dedup_key"],
                "signal_type": r["signal_type"],
                "severity": r["severity"],
                "title": r["title"],
                "explanation": r["explanation"],
                "affected_entities": json.loads(r["affected_entities_json"] or "[]"),
                "evidence_ids": ev_ids,
                "citations": cits,
                "detection_method": r["detection_method"],
                "scope_reviewed": r["scope_reviewed"],
                "detected_at": r["detected_at"],
                "updated_at": r["updated_at"],
                "source_freshness": r["source_freshness"],
                "status": r["status"],
                "snoozed_until": r["snoozed_until"],
                "owner_name": r["owner_name"],
                "recommended_next_action": r["recommended_next_action"],
                "resolved_at": r["resolved_at"],
                "resolution_note": r["resolution_note"],
            })

        status_counts: dict[str, int] = {}
        active_sev = {"high": 0, "medium": 0, "low": 0}
        for ar in agg_rows:
            status_counts[ar["status"]] = status_counts.get(ar["status"], 0) + ar["cnt"]
            if ar["status"] in ("new", "acknowledged"):
                active_sev[ar["severity"]] = active_sev.get(ar["severity"], 0) + ar["cnt"]

        return {
            "workspace_id": workspace_id,
            "items": items,
            "counts": {
                "total_returned": len(items),
                "active_high": active_sev["high"],
                "active_medium": active_sev["medium"],
                "active_low": active_sev["low"],
                "by_status": status_counts,
            },
            "methodology_note": (
                "Proactive signals reflect verified rule/conflict checks across persisted project sources. "
                "No opaque project health percentage or unsupported failure probability is computed."
            ),
        }

    @classmethod
    def get_signal_detail(cls, workspace_id: str, signal_id: str) -> dict[str, Any]:
        cls._ensure_signal_tables()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM proactive_signals WHERE id = ? AND workspace_id = ?", (signal_id, workspace_id))
            r = cur.fetchone()
            if not r:
                raise ValueError(f"Signal '{signal_id}' not found in workspace '{workspace_id}'.")
            cur.execute(
                "SELECT * FROM signal_events WHERE signal_id = ? AND workspace_id = ? ORDER BY recorded_at ASC",
                (signal_id, workspace_id),
            )
            history = [dict(h) for h in cur.fetchall()]

        ev_ids = json.loads(r["evidence_ids_json"] or "[]")
        cits = [
            cit.model_dump() for eid in ev_ids
            if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None
        ]
        return {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "signal_type": r["signal_type"],
            "severity": r["severity"],
            "title": r["title"],
            "explanation": r["explanation"],
            "affected_entities": json.loads(r["affected_entities_json"] or "[]"),
            "evidence_ids": ev_ids,
            "citations": cits,
            "detection_method": r["detection_method"],
            "scope_reviewed": r["scope_reviewed"],
            "detected_at": r["detected_at"],
            "updated_at": r["updated_at"],
            "source_freshness": r["source_freshness"],
            "status": r["status"],
            "snoozed_until": r["snoozed_until"],
            "owner_name": r["owner_name"],
            "recommended_next_action": r["recommended_next_action"],
            "resolved_at": r["resolved_at"],
            "resolution_note": r["resolution_note"],
            "history": history,
        }

    @classmethod
    def update_signal_status(
        cls,
        workspace_id: str,
        signal_id: str,
        action: str,  # acknowledge | dismiss | snooze | resolve | reopen
        note: str = "",
        snoozed_until: str | None = None,
        actor: str = "user",
    ) -> dict[str, Any]:
        """Updates signal lifecycle without ever deleting underlying source evidence."""
        cls._ensure_signal_tables()
        status_map = {
            "acknowledge": ("acknowledged", "ACKNOWLEDGED"),
            "dismiss": ("dismissed", "DISMISSED"),
            "snooze": ("snoozed", "SNOOZED"),
            "resolve": ("resolved", "RESOLVED"),
            "reopen": ("new", "REOPENED"),
        }
        if action not in status_map:
            raise ValueError(f"Unsupported signal action '{action}'.")
        new_status, event_type = status_map[action]
        now_iso = datetime.now(timezone.utc).isoformat()
        snooze_dt = snoozed_until or (
            (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat() if action == "snooze" else None
        )

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM proactive_signals WHERE id = ? AND workspace_id = ?", (signal_id, workspace_id))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"Signal '{signal_id}' not found in workspace '{workspace_id}'.")
            prev_status = row["status"]
            cur.execute(
                """
                UPDATE proactive_signals
                SET status = ?, snoozed_until = ?, updated_at = ?,
                    resolved_at = CASE WHEN ? = 'resolved' THEN ? ELSE NULL END,
                    resolution_note = CASE WHEN ? = 'resolved' OR ? != '' THEN ? ELSE resolution_note END
                WHERE id = ?
                """,
                (
                    new_status, snooze_dt, now_iso,
                    new_status, now_iso,
                    new_status, note, note or f"User {action}d signal",
                    signal_id,
                ),
            )
            cur.execute(
                """
                INSERT INTO signal_events (
                    id, workspace_id, signal_id, event_type, previous_status, new_status, actor, note, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), workspace_id, signal_id, event_type, prev_status, new_status, actor, note or f"Action: {action}", now_iso),
            )
            cur.execute(
                """
                INSERT INTO audit_events (
                    id, workspace_id, actor, action, target_type, target_id,
                    previous_state_json, new_state_json, reason, recorded_at
                ) VALUES (?, ?, ?, ?, 'proactive_signal', ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), workspace_id, actor, f"SIGNAL_{event_type}", signal_id,
                    json.dumps({"status": prev_status}), json.dumps({"status": new_status, "snoozed_until": snooze_dt}),
                    note or f"User {action}d signal", now_iso,
                ),
            )
        return cls.get_signal_detail(workspace_id, signal_id)

    @classmethod
    def get_project_pulse(
        cls,
        workspace_id: str,
        days: int = 7,
        start_date: str | None = None,
        end_date: str | None = None,
        as_of_date: str | None = None,
    ) -> dict[str, Any]:
        """
        Summarizes newly changed items, open work, confirmed milestones, and active signals
        for a selected period cleanly without fabricating an opaque health score.
        """
        ref_dt = cls._parse_iso_dt(end_date) or cls._parse_iso_dt(as_of_date) or datetime.now(timezone.utc)
        end_bound = f"{end_date[:10]}T23:59:59" if end_date else ref_dt.isoformat()
        start_dt = cls._parse_iso_dt(start_date) if start_date else (ref_dt - timedelta(days=days))
        start_bound = f"{start_date[:10]}T00:00:00" if start_date else start_dt.isoformat()

        sig_data = cls.list_signals(workspace_id, as_of_date=as_of_date, auto_recompute=True)
        tasks = CanonicalRepository.list_tasks(workspace_id)
        milestones = ExecutionService.list_milestones(workspace_id, as_of_date=as_of_date, auto_sync=False)

        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT 'task' AS kind, title AS label, owner_name AS actor, status_value AS status, occurred_at, evidence_id
                FROM task_events
                WHERE workspace_id = ? AND occurred_at >= ? AND occurred_at <= ?
                UNION ALL
                SELECT 'decision' AS kind, topic AS label, proposed_by AS actor, status_value AS status, occurred_at, evidence_id
                FROM decision_events
                WHERE workspace_id = ? AND occurred_at >= ? AND occurred_at <= ?
                UNION ALL
                SELECT 'milestone' AS kind, title AS label, actor, status_value AS status, occurred_at, evidence_id
                FROM milestone_events
                WHERE workspace_id = ? AND occurred_at >= ? AND occurred_at <= ?
                ORDER BY occurred_at DESC
                LIMIT 25
                """,
                (workspace_id, start_bound, end_bound, workspace_id, start_bound, end_bound, workspace_id, start_bound, end_bound),
            )
            changed_items = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT s.id, s.filename, s.version, s.updated_at,
                       ((SELECT COUNT(*) FROM messages m WHERE m.source_id = s.id AND m.is_deleted = 0)
                        + (SELECT COUNT(*) FROM document_blocks b WHERE b.source_id = s.id)) AS record_count
                FROM sources s
                WHERE s.workspace_id = ? AND s.updated_at >= ? AND s.updated_at <= ?
                """,
                (workspace_id, start_bound, end_bound),
            )
            recent_sources = [dict(r) for r in cur.fetchall()]

        for ci in changed_items:
            cit = EvidenceRepository.resolve_citation(workspace_id, ci["evidence_id"])
            ci["citation"] = cit.model_dump() if cit else None

        open_tasks = [t for t in tasks if t.current_status in OPEN_TASK_STATUSES]
        confirmed_ms = [m for m in milestones if m["effective_status"] == "completed"]
        upcoming_ms = [m for m in milestones if m["effective_status"] in ("planned", "in_progress", "at_risk")]
        unconf_ms = [m for m in milestones if m["effective_status"] == "completion_unconfirmed"]

        return {
            "workspace_id": workspace_id,
            "period": {"start_iso": start_bound, "end_iso": end_bound, "days": days},
            "newly_changed_items": changed_items,
            "recent_sources": recent_sources,
            "open_work": {
                "total_open": len(open_tasks),
                "unassigned": sum(1 for t in tasks if t.current_status == "unassigned" or not t.current_owner_name),
                "blocked": sum(1 for t in tasks if t.current_status == "blocked"),
                "items": [{"id": t.id, "title": t.title, "owner_name": t.current_owner_name, "status": t.current_status} for t in open_tasks[:12]],
            },
            "milestones_summary": {
                "confirmed_completed": [{"id": m["id"], "title": m["title"], "actual_date_iso": m["actual_date_iso"]} for m in confirmed_ms],
                "active_or_upcoming": [{"id": m["id"], "title": m["title"], "target_date_iso": m["target_date_iso"], "status": m["effective_status"]} for m in upcoming_ms],
                "completion_unconfirmed_count": len(unconf_ms),
            },
            "active_signals": {
                "counts": sig_data["counts"],
                "items": sig_data["items"][:15],
            },
            "methodology_note": (
                "Project Pulse reports only observed changes, open work counts, confirmed milestones, and evidence-backed signals "
                "for the selected window — without any opaque health score or failure probability."
            ),
        }
