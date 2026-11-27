import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from src.backend.config import settings
from src.backend.database import get_db
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.retrieval.router import RoutedRetriever
from src.backend.services.execution_service import ExecutionService, OPEN_TASK_STATUSES
from src.backend.services.graph_service import GraphService
from src.backend.services.signal_service import SignalService
from src.backend.services.temporal_service import TemporalService


class ProviderUnavailableError(RuntimeError):
    """Raised when require_llm=True is requested without a configured external model provider."""


class WorkflowService:
    """
    Phase 13 Workflows:
    - Smart Reply Suggestions (grounded, editable, audited versions, NEVER auto-sent)
    - Meeting Preparation Assistant (confirmed vs inferred attendees, evidence-linked agenda items)
    - New Member Onboarding Brief (role-tailored, cutoff-aware, confirmed vs unverified separation)
    """

    @staticmethod
    def _resolve_provider(require_llm: bool = False) -> tuple[str, str]:
        has_key = bool(settings.GEMINI_API_KEY or settings.OPENAI_API_KEY)
        if has_key:
            return "llm_grounded", "Model provider configured; output remains strictly bounded to verified evidence."
        if require_llm:
            raise ProviderUnavailableError(
                "Model provider is unavailable: configure GEMINI_API_KEY or OPENAI_API_KEY. "
                "Non-generative deterministic grounded workflows remain usable without a provider key."
            )
        return (
            "deterministic_grounded",
            "External LLM provider unavailable (no API key configured); generated strictly from verified workspace evidence.",
        )

    @staticmethod
    def _create_run(workspace_id: str, workflow_type: str, inputs: dict[str, Any], provider_mode: str) -> str:
        run_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO workflow_runs (
                    id, workspace_id, workflow_type, status, provider_mode,
                    inputs_snapshot_json, started_at
                ) VALUES (?, ?, ?, 'queued', ?, ?, ?)
                """,
                (run_id, workspace_id, workflow_type, provider_mode, json.dumps(inputs), now),
            )
            cur.execute("UPDATE workflow_runs SET status = 'running' WHERE id = ?", (run_id,))
        return run_id

    @staticmethod
    def _finish_run(run_id: str, output_id: str | None = None, error_message: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        status = "failed" if error_message else "completed"
        with get_db() as conn:
            conn.execute(
                """
                UPDATE workflow_runs
                SET status = ?, output_id = ?, error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (status, output_id, error_message, now, run_id),
            )

    @staticmethod
    def list_workflow_runs(workspace_id: str, workflow_type: str | None = None) -> list[dict[str, Any]]:
        with get_db() as conn:
            cur = conn.cursor()
            if workflow_type:
                cur.execute(
                    "SELECT * FROM workflow_runs WHERE workspace_id = ? AND workflow_type = ? ORDER BY started_at DESC LIMIT 50",
                    (workspace_id, workflow_type),
                )
            else:
                cur.execute(
                    "SELECT * FROM workflow_runs WHERE workspace_id = ? ORDER BY started_at DESC LIMIT 50",
                    (workspace_id,),
                )
            return [dict(r) for r in cur.fetchall()]

    # =========================================================================
    # A. SMART REPLY SUGGESTIONS
    # =========================================================================

    @classmethod
    def _gather_reply_context(
        cls,
        workspace_id: str,
        target_type: str,
        target_id: str | None,
        custom_text: str | None,
    ) -> dict[str, Any]:
        target_excerpt = (custom_text or "").strip()
        target_sender = None
        source_ids: list[str] = []
        evidence_ids: list[str] = []
        context_lines: list[dict[str, Any]] = []

        with get_db() as conn:
            cur = conn.cursor()
            if target_type == "message" and target_id:
                cur.execute(
                    "SELECT id, source_id, sender, content, raw_timestamp, occurred_at, line_start FROM messages WHERE id = ? AND workspace_id = ?",
                    (target_id, workspace_id),
                )
                msg = cur.fetchone()
                if not msg:
                    raise ValueError(f"Message '{target_id}' not found in workspace '{workspace_id}'.")
                target_excerpt = msg["content"]
                target_sender = msg["sender"]
                source_ids.append(msg["source_id"])
                ev_id = ExecutionService._ensure_evidence(workspace_id, msg["source_id"], "message", msg["id"], msg["content"])
                evidence_ids.append(ev_id)

                # Load nearby context messages from the same source (±4 lines)
                cur.execute(
                    """
                    SELECT id, source_id, sender, content, raw_timestamp, occurred_at, line_start
                    FROM messages
                    WHERE workspace_id = ? AND source_id = ? AND is_deleted = 0 AND is_system = 0
                      AND ABS(line_start - ?) <= 4
                    ORDER BY line_start ASC
                    """,
                    (workspace_id, msg["source_id"], msg["line_start"]),
                )
                for cm in cur.fetchall():
                    ceid = ExecutionService._ensure_evidence(workspace_id, cm["source_id"], "message", cm["id"], cm["content"])
                    if ceid not in evidence_ids:
                        evidence_ids.append(ceid)
                    context_lines.append({"sender": cm["sender"], "content": cm["content"], "evidence_id": ceid, "occurred_at": cm["occurred_at"]})

            elif target_type == "thread" and target_id:
                cur.execute("SELECT id, title FROM discussion_threads WHERE id = ? AND workspace_id = ?", (target_id, workspace_id))
                th = cur.fetchone()
                if not th:
                    raise ValueError(f"Discussion thread '{target_id}' not found in workspace.")
                target_excerpt = th["title"]
                cur.execute(
                    """
                    SELECT m.id, m.source_id, m.sender, m.content, m.occurred_at
                    FROM discussion_thread_messages dtm
                    JOIN messages m ON m.id = dtm.message_id
                    WHERE dtm.thread_id = ? AND dtm.workspace_id = ? AND dtm.is_removed = 0
                    ORDER BY m.occurred_at ASC
                    LIMIT 10
                    """,
                    (target_id, workspace_id),
                )
                for tm in cur.fetchall():
                    if tm["source_id"] not in source_ids:
                        source_ids.append(tm["source_id"])
                    ceid = ExecutionService._ensure_evidence(workspace_id, tm["source_id"], "message", tm["id"], tm["content"])
                    evidence_ids.append(ceid)
                    context_lines.append({"sender": tm["sender"], "content": tm["content"], "evidence_id": ceid, "occurred_at": tm["occurred_at"]})
                if context_lines:
                    target_excerpt = f"{th['title']}: {context_lines[-1]['content']}"
                    target_sender = context_lines[-1]["sender"]

            elif target_type == "answer" and target_id:
                cur.execute("SELECT id, answer_text, claims_json FROM answers WHERE id = ? AND workspace_id = ?", (target_id, workspace_id))
                ans = cur.fetchone()
                if not ans:
                    raise ValueError(f"Assistant answer '{target_id}' not found in workspace.")
                target_excerpt = ans["answer_text"][:280]
                cur.execute("SELECT evidence_id FROM answer_evidence WHERE answer_id = ? AND workspace_id = ?", (target_id, workspace_id))
                for r in cur.fetchall():
                    cit = EvidenceRepository.resolve_citation(workspace_id, r["evidence_id"])
                    if cit:
                        if cit.source_id not in source_ids:
                            source_ids.append(cit.source_id)
                        evidence_ids.append(cit.evidence_id)
                        context_lines.append({"sender": cit.sender or cit.source_filename, "content": cit.exact_excerpt, "evidence_id": cit.evidence_id, "occurred_at": cit.occurred_at})

            else:
                if not target_excerpt:
                    raise ValueError("Either a valid target_id or target_text prompt is required for Smart Reply.")
                ret = RoutedRetriever.retrieve(workspace_id=workspace_id, question=target_excerpt, top_k=5)
                for c in ret.candidates:
                    if c.source_id and c.source_id not in source_ids:
                        source_ids.append(c.source_id)
                    if c.evidence_id and c.evidence_id not in evidence_ids:
                        evidence_ids.append(c.evidence_id)
                        context_lines.append({"sender": c.sender or c.source_filename, "content": c.excerpt, "evidence_id": c.evidence_id, "occurred_at": c.occurred_at})

        # Cross-reference workspace tasks, decisions, and contradictions matching target topic tokens
        topic_toks = {t for t in re.findall(r"[a-z0-9]+", target_excerpt.lower()) if len(t) >= 3}
        all_tasks = CanonicalRepository.list_tasks(workspace_id)
        all_decisions = CanonicalRepository.list_decisions(workspace_id)
        dep_data = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)

        matched_tasks = [
            t for t in all_tasks
            if topic_toks.intersection(set(re.findall(r"[a-z0-9]+", t.title.lower())))
        ]
        matched_decisions = [
            d for d in all_decisions
            if topic_toks.intersection(set(re.findall(r"[a-z0-9]+", f"{d.topic} {d.current_decision_text}".lower())))
        ]

        contradictions: list[str] = []
        uncertain_points: list[str] = []
        claims_review: list[dict[str, Any]] = []

        for t in matched_tasks:
            for eid in t.evidence_ids[:2]:
                if eid not in evidence_ids:
                    evidence_ids.append(eid)
            if t.has_conflict:
                contradictions.append(
                    f"Task '{t.title}' has conflicting records: {t.conflict_notes or 'contradictory claims across sources'}."
                )
                claims_review.append({
                    "claim_text": f"Conflict detected on task '{t.title}' ({t.conflict_notes or 'needs resolution'})",
                    "evidence_ids": t.evidence_ids[:2],
                    "epistemic_status": "conflicted",
                })
            else:
                ep = "confirmed" if t.current_status in ("completed", "assigned", "in_progress") and t.current_owner_name else "unconfirmed"
                claims_review.append({
                    "claim_text": f"Task '{t.title}': status={t.current_status}, owner={t.current_owner_name or 'unassigned'}"
                    + (f", target={t.commitment_date}" if t.commitment_date else ""),
                    "evidence_ids": t.evidence_ids[:2],
                    "epistemic_status": ep,
                })
                if t.current_status == "completion_unconfirmed":
                    uncertain_points.append(f"Completion of '{t.title}' is not yet confirmed by corroborating evidence.")
                if not t.current_owner_name or t.current_status == "unassigned":
                    uncertain_points.append(f"No explicit owner is assigned to '{t.title}'.")
                if not t.commitment_date:
                    uncertain_points.append(f"No prior explicit commitment or due date exists for '{t.title}'.")

            chain = dep_data["chains"].get(t.id, {})
            for blk in chain.get("upstream_blockers", []):
                if blk["current_status"] not in ("completed", "cancelled"):
                    claims_review.append({
                        "claim_text": f"'{t.title}' has unresolved blocker: '{blk['title']}' ({blk['current_status']})",
                        "evidence_ids": [blk["evidence_id"]] if blk.get("evidence_id") else [],
                        "epistemic_status": "confirmed",
                    })

        # Detect contradictions directly across matched decisions or opposing context messages
        by_topic: dict[str, list] = {}
        for d in matched_decisions:
            by_topic.setdefault(d.normalized_topic, []).append(d)
            for eid in d.evidence_ids[:2]:
                if eid not in evidence_ids:
                    evidence_ids.append(eid)
            if d.has_conflict:
                contradictions.append(f"Decision '{d.topic}' has conflicting claims: {d.conflict_notes or d.current_decision_text}.")
            claims_review.append({
                "claim_text": f"Decision '{d.topic}' ({d.current_status}): {d.current_decision_text[:110]}",
                "evidence_ids": d.evidence_ids[:2],
                "epistemic_status": "conflicted" if d.has_conflict else ("confirmed" if d.current_status == "confirmed" else "unconfirmed"),
            })

        insufficient_context = len(context_lines) == 0 and len(matched_tasks) == 0 and len(matched_decisions) == 0
        if not matched_tasks:
            uncertain_points.append("No prior explicit task commitment or confirmed deadline was found for this message in reviewed sources.")
        if insufficient_context:
            uncertain_points.append("Insufficient project context: sources do not provide enough facts to draft a definitive update.")

        return {
            "target_excerpt": target_excerpt,
            "target_sender": target_sender,
            "source_ids": list(dict.fromkeys(source_ids)),
            "evidence_ids": list(dict.fromkeys(evidence_ids)),
            "context_lines": context_lines,
            "matched_tasks": matched_tasks,
            "matched_decisions": matched_decisions,
            "contradictions": contradictions,
            "uncertain_points": list(dict.fromkeys(uncertain_points)),
            "claims_review": claims_review,
            "insufficient_context": insufficient_context,
        }

    @staticmethod
    def _compose_reply_text(
        ctx: dict[str, Any],
        intent: str,
        tone: str,
        length_pref: str,
        language: str,
    ) -> str:
        lines: list[str] = []
        salutation = ""
        if ctx.get("target_sender") and tone == "friendly_team":
            salutation = f"Hi {ctx['target_sender']}, "
        elif ctx.get("target_sender") and tone == "concise_professional":
            salutation = f"{ctx['target_sender']} — "

        if ctx["insufficient_context"]:
            if language == "hinglish":
                return (
                    f"{salutation}Reviewed project sources mein is par abhi enough verified details nahi hain. "
                    f"Kya aap current owner/status confirm kar sakte hain? (Draft — koi timeline assume nahi ki gayi hai.)"
                )
            return (
                f"{salutation}Reviewed project sources do not yet contain enough verified facts to confirm status or dates on this point. "
                f"Could the team confirm the current owner and status? [Uncertain — no commitment assumed]"
            )

        # Fact sentences strictly from matched tasks/decisions
        facts: list[str] = []
        for t in ctx["matched_tasks"][:3]:
            owner_part = f"owned by {t.current_owner_name}" if t.current_owner_name else "currently unassigned"
            date_part = f" (recorded target: {t.commitment_date})" if t.commitment_date else " (no recorded target date)"
            facts.append(f"Per recorded history, '{t.title}' is {t.current_status}, {owner_part}{date_part}.")

        for d in ctx["matched_decisions"][:2]:
            if d.current_status == "confirmed":
                facts.append(f"Confirmed decision on {d.topic}: \"{d.current_decision_text[:120]}\".")

        if not facts and ctx["context_lines"]:
            latest_ctx = ctx["context_lines"][-1]
            facts.append(f"Latest recorded note ({latest_ctx['sender'] or 'Source'}): \"{latest_ctx['content'][:120]}\".")

        if tone == "concise_professional" or intent == "clarify":
            lines.append(f"{salutation}{facts[0] if facts else ''}".strip())
            if length_pref != "short" and len(facts) > 1:
                lines.extend(facts[1:])
        else:
            lines.append(f"{salutation}{' '.join(facts[:1 if length_pref == 'short' else 3])}".strip())

        if ctx["contradictions"]:
            lines.append(f"Conflicting records noted: {ctx['contradictions'][0]} Please confirm which record stands before acting.")
        elif ctx["uncertain_points"] and length_pref != "short":
            lines.append(f"Needs confirmation: {ctx['uncertain_points'][0]}")

        if intent == "blocker_followup":
            lines.append("Please share what is needed to unblock next steps.")
        elif intent == "status_update":
            lines.append("Please confirm if the current status has changed.")

        return "\n".join(l for l in lines if l)

    @classmethod
    def generate_reply_draft(
        cls,
        workspace_id: str,
        target_type: str = "custom",
        target_id: str | None = None,
        target_text: str | None = None,
        intent: str = "clarify",
        tone: str = "concise_professional",
        length_pref: str = "medium",
        language: str = "en",
        parent_draft_id: str | None = None,
        require_llm: bool = False,
    ) -> dict[str, Any]:
        inputs = {
            "target_type": target_type,
            "target_id": target_id,
            "target_text": target_text,
            "intent": intent,
            "tone": tone,
            "length_pref": length_pref,
            "language": language,
            "require_llm": require_llm,
        }
        provider_mode = "llm_grounded" if require_llm else "deterministic_grounded"
        run_id = cls._create_run(workspace_id, "smart_reply", inputs, provider_mode)

        try:
            provider_mode, provider_notice = cls._resolve_provider(require_llm=require_llm)
            ctx = cls._gather_reply_context(workspace_id, target_type, target_id, target_text)
            draft_text = cls._compose_reply_text(ctx, intent, tone, length_pref, language)

            version = 1
            if parent_draft_id:
                with get_db() as conn:
                    row = conn.execute("SELECT version FROM reply_drafts WHERE id = ? AND workspace_id = ?", (parent_draft_id, workspace_id)).fetchone()
                    if row:
                        version = row["version"] + 1

            draft_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO reply_drafts (
                        id, workspace_id, run_id, target_type, target_id, target_excerpt,
                        intent, tone, length_pref, language, draft_text, edited_text,
                        version, parent_draft_id, source_ids_json, evidence_ids_json,
                        claims_review_json, uncertain_points_json, contradictions_json,
                        insufficient_context, is_copied, is_sent, provider_notice, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
                    """,
                    (
                        draft_id, workspace_id, run_id, target_type, target_id, ctx["target_excerpt"],
                        intent, tone, length_pref, language, draft_text, draft_text,
                        version, parent_draft_id, json.dumps(ctx["source_ids"]), json.dumps(ctx["evidence_ids"]),
                        json.dumps(ctx["claims_review"]), json.dumps(ctx["uncertain_points"]),
                        json.dumps(ctx["contradictions"]), 1 if ctx["insufficient_context"] else 0,
                        provider_notice, now, now,
                    ),
                )
            cls._finish_run(run_id, output_id=draft_id)
            return cls.get_reply_draft(workspace_id, draft_id)
        except Exception as exc:
            cls._finish_run(run_id, error_message=str(exc))
            raise

    @staticmethod
    def get_reply_draft(workspace_id: str, draft_id: str) -> dict[str, Any]:
        with get_db() as conn:
            r = conn.execute("SELECT * FROM reply_drafts WHERE id = ? AND workspace_id = ?", (draft_id, workspace_id)).fetchone()
            if not r:
                raise ValueError(f"Reply draft '{draft_id}' not found in workspace '{workspace_id}'.")
            run = conn.execute("SELECT status, provider_mode, started_at, finished_at FROM workflow_runs WHERE id = ?", (r["run_id"],)).fetchone()
        ev_ids = json.loads(r["evidence_ids_json"] or "[]")
        cits = [cit.model_dump() for eid in ev_ids if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None]
        return {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "run_id": r["run_id"],
            "run_status": run["status"] if run else "completed",
            "target_type": r["target_type"],
            "target_id": r["target_id"],
            "target_excerpt": r["target_excerpt"],
            "intent": r["intent"],
            "tone": r["tone"],
            "length_pref": r["length_pref"],
            "language": r["language"],
            "draft_text": r["draft_text"],
            "edited_text": r["edited_text"] or r["draft_text"],
            "version": r["version"],
            "parent_draft_id": r["parent_draft_id"],
            "source_ids": json.loads(r["source_ids_json"] or "[]"),
            "evidence_ids": ev_ids,
            "citations": cits,
            "claims_review": json.loads(r["claims_review_json"] or "[]"),
            "uncertain_points": json.loads(r["uncertain_points_json"] or "[]"),
            "contradictions": json.loads(r["contradictions_json"] or "[]"),
            "insufficient_context": bool(r["insufficient_context"]),
            "is_copied": bool(r["is_copied"]),
            "copied_at": r["copied_at"],
            "is_sent": bool(r["is_sent"]),  # Always False
            "provider_notice": r["provider_notice"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }

    @classmethod
    def list_reply_drafts(cls, workspace_id: str) -> list[dict[str, Any]]:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT id FROM reply_drafts WHERE workspace_id = ? ORDER BY updated_at DESC LIMIT 30",
                (workspace_id,),
            ).fetchall()
        return [cls.get_reply_draft(workspace_id, r["id"]) for r in rows]

    @classmethod
    def update_reply_draft(cls, workspace_id: str, draft_id: str, edited_text: str) -> dict[str, Any]:
        """Saves user edit onto draft while preserving original draft_text, provenance & is_sent=False."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id, edited_text FROM reply_drafts WHERE id = ? AND workspace_id = ?", (draft_id, workspace_id))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"Reply draft '{draft_id}' not found.")
            cur.execute(
                "UPDATE reply_drafts SET edited_text = ?, version = version + 1, updated_at = ?, is_sent = 0 WHERE id = ?",
                (edited_text, now, draft_id),
            )
        return cls.get_reply_draft(workspace_id, draft_id)

    @classmethod
    def transform_reply_draft(
        cls,
        workspace_id: str,
        draft_id: str,
        action: str,  # shorten | clearer | change_tone | regenerate
        tone: str | None = None,
    ) -> dict[str, Any]:
        orig = cls.get_reply_draft(workspace_id, draft_id)
        if action == "shorten":
            new_len = "short"
            new_tone = orig["tone"]
        elif action == "clearer":
            new_len = "detailed"
            new_tone = "direct_factual"
        elif action == "change_tone":
            new_len = orig["length_pref"]
            new_tone = tone or ("friendly_team" if orig["tone"] == "concise_professional" else "concise_professional")
        elif action == "regenerate":
            new_len = orig["length_pref"]
            new_tone = tone or orig["tone"]
        else:
            raise ValueError(f"Unsupported transform action '{action}'.")

        return cls.generate_reply_draft(
            workspace_id=workspace_id,
            target_type=orig["target_type"],
            target_id=orig["target_id"],
            target_text=orig["target_excerpt"],
            intent=orig["intent"],
            tone=new_tone,
            length_pref=new_len,
            language=orig["language"],
            parent_draft_id=orig["id"],
        )

    @classmethod
    def mark_draft_copied(cls, workspace_id: str, draft_id: str) -> dict[str, Any]:
        """Records clipboard copy while keeping is_sent strictly False (never auto-sends)."""
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE reply_drafts SET is_copied = 1, copied_at = ?, is_sent = 0 WHERE id = ? AND workspace_id = ?",
                (now, draft_id, workspace_id),
            )
            if cur.rowcount == 0:
                raise ValueError(f"Reply draft '{draft_id}' not found.")
        return cls.get_reply_draft(workspace_id, draft_id)

    # =========================================================================
    # B. MEETING PREPARATION ASSISTANT
    # =========================================================================

    @classmethod
    def generate_meeting_agenda(
        cls,
        workspace_id: str,
        title: str | None = None,
        meeting_datetime: str | None = None,
        topics: list[str] | None = None,
        participants: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        parent_report_id: str | None = None,
        require_llm: bool = False,
    ) -> dict[str, Any]:
        topics_clean = [t.strip() for t in (topics or []) if t.strip()]
        confirmed_attendees = [p.strip() for p in (participants or []) if p.strip()]
        inputs = {
            "title": title,
            "meeting_datetime": meeting_datetime,
            "topics": topics_clean,
            "confirmed_attendees": confirmed_attendees,
            "start_date": start_date,
            "end_date": end_date,
        }
        run_id = cls._create_run(workspace_id, "meeting_agenda", inputs, "llm_grounded" if require_llm else "deterministic_grounded")

        try:
            _, provider_notice = cls._resolve_provider(require_llm=require_llm)
            ExecutionService.sync_execution_intelligence(workspace_id)
            sig_res = SignalService.list_signals(workspace_id, auto_recompute=True)

            tasks = CanonicalRepository.list_tasks(workspace_id)
            decisions = CanonicalRepository.list_decisions(workspace_id)
            dep_data = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)
            milestones = ExecutionService.list_milestones(workspace_id, auto_sync=False)

            def _in_range(iso_ts: str | None) -> bool:
                if not iso_ts:
                    return True
                if start_date and iso_ts < start_date:
                    return False
                if end_date:
                    eb = f"{end_date}T23:59:59" if len(end_date) == 10 else end_date
                    if iso_ts > eb:
                        return False
                return True

            def _topic_match(txt: str) -> bool:
                if not topics_clean:
                    return True
                low = txt.lower()
                return any(tp.lower() in low for tp in topics_clean)

            # Determine inferred people discussed (distinct from user-confirmed attendees)
            with get_db() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT DISTINCT sender FROM messages WHERE workspace_id = ? AND sender IS NOT NULL AND is_deleted = 0",
                    (workspace_id,),
                )
                msg_senders = [r["sender"] for r in cur.fetchall()]
            confirmed_low = {a.lower() for a in confirmed_attendees}
            inferred_people = sorted({
                p for p in (msg_senders + [t.current_owner_name for t in tasks if t.current_owner_name])
                if p and p.lower() not in confirmed_low
            })

            all_ev_ids: list[str] = []
            sections: list[dict[str, Any]] = []

            # Section 1: Meeting Logistics & Attendance (Never invents missing date or attendees)
            sections.append({
                "key": "logistics",
                "title": "Meeting Details & Attendance",
                "epistemic_status": "confirmed" if (meeting_datetime and confirmed_attendees) else "mixed_confirmed_and_inferred",
                "items": [
                    {
                        "label": f"Scheduled time: {meeting_datetime or 'Not specified by user (not invented)'}",
                        "suggested_question": "Confirm agenda timebox and attendees.",
                        "evidence_ids": [],
                        "epistemic_status": "confirmed" if meeting_datetime else "unconfirmed",
                    },
                    {
                        "label": (
                            f"Confirmed attendees ({len(confirmed_attendees)}): {', '.join(confirmed_attendees)}"
                            if confirmed_attendees else "Confirmed attendees: None specified yet"
                        ),
                        "suggested_question": "Confirm who will attend.",
                        "evidence_ids": [],
                        "epistemic_status": "confirmed" if confirmed_attendees else "unconfirmed",
                    },
                    {
                        "label": (
                            f"Inferred project contributors (attendance NOT confirmed): {', '.join(inferred_people)}"
                            if inferred_people else "Inferred contributors: None found"
                        ),
                        "suggested_question": "Check if any additional contributors need to be invited.",
                        "evidence_ids": [],
                        "epistemic_status": "inferred",
                    },
                ],
                "evidence_ids": [],
            })

            # Section 2: Real Blockers & Dependency Chains
            blocker_items = []
            for e in dep_data["edges"]:
                if e["is_removed"] or not _in_range(e["occurred_at"]) or not _topic_match(f"{e['from_task_title']} {e['to_task_title']}"):
                    continue
                eids = [e["evidence_id"]] if e.get("evidence_id") else []
                all_ev_ids.extend(eids)
                blocker_items.append({
                    "label": f"{e['from_task_title']} {e['dependency_type']} {e['to_task_title']} ({'inferred' if e['is_inferred'] else 'explicit'})",
                    "suggested_question": f"What is required to complete '{e['from_task_title']}' and unblock '{e['to_task_title']}'?",
                    "evidence_ids": eids,
                    "epistemic_status": "inferred" if e["is_inferred"] else "confirmed",
                })
            for t in tasks:
                if t.current_status == "blocked" and _in_range(t.occurred_at) and _topic_match(t.title):
                    all_ev_ids.extend(t.evidence_ids[:2])
                    blocker_items.append({
                        "label": f"Blocked task: {t.title} (owner: {t.current_owner_name or 'unassigned'})",
                        "suggested_question": f"Who owns unblocking '{t.title}'?",
                        "evidence_ids": t.evidence_ids[:2],
                        "epistemic_status": "confirmed",
                    })
            if blocker_items:
                sections.append({
                    "key": "blockers",
                    "title": "Explicit Blockers & Dependency Risks",
                    "epistemic_status": "confirmed",
                    "items": blocker_items[:10],
                    "evidence_ids": list(dict.fromkeys(eid for it in blocker_items for eid in it["evidence_ids"])),
                })

            # Section 3: Unresolved & Unassigned Tasks
            task_items = []
            for t in tasks:
                if t.current_status not in ("completed", "cancelled") and _in_range(t.occurred_at) and _topic_match(t.title):
                    all_ev_ids.extend(t.evidence_ids[:2])
                    q_prompt = (
                        f"Assign an explicit owner for '{t.title}'."
                        if not t.current_owner_name or t.current_status == "unassigned"
                        else f"Confirm progress and target date for '{t.title}' ({t.current_owner_name})."
                    )
                    task_items.append({
                        "label": f"[{t.current_status}] {t.title} — owner: {t.current_owner_name or 'Unassigned'}",
                        "suggested_question": q_prompt,
                        "evidence_ids": t.evidence_ids[:2],
                        "epistemic_status": "conflicted" if t.has_conflict else ("unconfirmed" if t.current_status in ("proposed", "completion_unconfirmed") else "confirmed"),
                    })
            sections.append({
                "key": "unresolved_tasks",
                "title": "Unresolved & Unassigned Work",
                "epistemic_status": "mixed_confirmed_and_inferred",
                "items": task_items[:12] or [{"label": "No unresolved tasks recorded in selected filter.", "suggested_question": "N/A", "evidence_ids": [], "epistemic_status": "confirmed"}],
                "evidence_ids": list(dict.fromkeys(eid for it in task_items for eid in it["evidence_ids"])),
            })

            # Section 4: Conflicting or Pending Decisions
            dec_items = []
            for d in decisions:
                if (d.has_conflict or d.current_status in ("proposed", "discussing", "conflicting")) and _in_range(d.occurred_at) and _topic_match(f"{d.topic} {d.current_decision_text}"):
                    all_ev_ids.extend(d.evidence_ids[:2])
                    dec_items.append({
                        "label": f"[{d.current_status}] {d.topic}: {d.current_decision_text[:100]}",
                        "suggested_question": f"Desired decision: finalize or resolve conflict on '{d.topic}'.",
                        "evidence_ids": d.evidence_ids[:2],
                        "epistemic_status": "conflicted" if d.has_conflict else "unconfirmed",
                    })
            if dec_items:
                sections.append({
                    "key": "decisions",
                    "title": "Conflicting & Pending Decisions",
                    "epistemic_status": "conflicted",
                    "items": dec_items,
                    "evidence_ids": list(dict.fromkeys(eid for it in dec_items for eid in it["evidence_ids"])),
                })

            # Section 5: Pending Confirmations & Unanswered Questions
            unans_items = []
            for sig in sig_res["items"]:
                if sig["signal_type"] in ("unanswered_question_or_request", "unconfirmed_commitment") and _topic_match(sig["title"]):
                    all_ev_ids.extend(sig["evidence_ids"][:2])
                    unans_items.append({
                        "label": sig["title"],
                        "suggested_question": sig["recommended_next_action"],
                        "evidence_ids": sig["evidence_ids"][:2],
                        "epistemic_status": "unconfirmed",
                    })
            if unans_items:
                sections.append({
                    "key": "pending_confirmations",
                    "title": "Pending Confirmations & Unanswered Questions",
                    "epistemic_status": "unconfirmed",
                    "items": unans_items[:8],
                    "evidence_ids": list(dict.fromkeys(eid for it in unans_items for eid in it["evidence_ids"])),
                })

            # Section 6: Upcoming Milestones (Explicit empty notice if none with future/unpassed target dates!)
            upcoming_ms = [
                m for m in milestones
                if (m.get("target_date_iso") or m.get("target_date_raw"))
                and not m["target_date_passed"]
                and m["effective_status"] != "completed"
                and _in_range(m.get("target_date_iso") or m["occurred_at"])
            ]
            ms_items = []
            for m in upcoming_ms:
                eids = [m["evidence_id"]] if m.get("evidence_id") else []
                all_ev_ids.extend(eids)
                ms_items.append({
                    "label": f"{m['title']} — target {m['target_date_iso'] or m['target_date_raw'] or 'unknown'} ({m['effective_status']})",
                    "suggested_question": f"Verify readiness for upcoming milestone '{m['title']}'.",
                    "evidence_ids": eids,
                    "epistemic_status": "confirmed",
                })
            if not ms_items:
                ms_items.append({
                    "label": "No upcoming milestones found in the reviewed date range and project sources.",
                    "suggested_question": "Confirm whether any new milestone target dates need to be set.",
                    "evidence_ids": [],
                    "epistemic_status": "unconfirmed",
                })
            sections.append({
                "key": "milestones",
                "title": "Upcoming Milestones",
                "epistemic_status": "confirmed" if upcoming_ms else "unconfirmed",
                "items": ms_items,
                "evidence_ids": list(dict.fromkeys(eid for it in ms_items for eid in it["evidence_ids"])),
            })

            report_title = title or (f"Meeting Agenda ({meeting_datetime})" if meeting_datetime else "Project Sync Meeting Agenda")
            md = cls._render_report_markdown(report_title, sections, provider_notice, inputs)
            report_id = cls._persist_report(
                workspace_id=workspace_id,
                run_id=run_id,
                report_type="meeting_agenda",
                title=report_title,
                content_markdown=md,
                evidence_ids=list(dict.fromkeys(all_ev_ids)),
                inputs_snapshot=inputs,
                sections=sections,
                provider_notice=provider_notice,
                parent_report_id=parent_report_id,
            )
            cls._finish_run(run_id, output_id=report_id)
            return cls.get_report(workspace_id, report_id)
        except Exception as exc:
            cls._finish_run(run_id, error_message=str(exc))
            raise

    # =========================================================================
    # C. NEW MEMBER ONBOARDING BRIEF
    # =========================================================================

    @classmethod
    def generate_onboarding_brief(
        cls,
        workspace_id: str,
        role: str = "General Contributor",
        cutoff_date: str | None = None,
        parent_report_id: str | None = None,
        require_llm: bool = False,
    ) -> dict[str, Any]:
        role_clean = role.strip() or "General Contributor"
        role_toks = {w for w in re.findall(r"[a-z0-9]+", role_clean.lower()) if len(w) >= 3}
        inputs = {"role": role_clean, "cutoff_date": cutoff_date}
        run_id = cls._create_run(workspace_id, "onboarding_brief", inputs, "llm_grounded" if require_llm else "deterministic_grounded")

        try:
            _, provider_notice = cls._resolve_provider(require_llm=require_llm)
            cutoff_bound = f"{cutoff_date[:10]}T23:59:59" if cutoff_date else None

            # Use time-travel state when cutoff_date is specified!
            if cutoff_date:
                snap = TemporalService.reconstruct_state_as_of(workspace_id, cutoff_date)
                snap_tasks = snap["tasks"]
                snap_decisions = snap["decisions"]
            else:
                ExecutionService.sync_execution_intelligence(workspace_id)
                snap_tasks = [t.model_dump() for t in CanonicalRepository.list_tasks(workspace_id)]
                snap_decisions = [d.model_dump() for d in CanonicalRepository.list_decisions(workspace_id)]

            GraphService.extract_workspace_graph(workspace_id, force=True)
            milestones = ExecutionService.list_milestones(workspace_id, as_of_date=cutoff_date, auto_sync=False)
            dep_data = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)

            with get_db() as conn:
                cur = conn.cursor()
                cutoff_clause = "AND m.occurred_at <= ?" if cutoff_bound else ""
                m_params = [workspace_id, cutoff_bound] if cutoff_bound else [workspace_id]
                cur.execute(
                    f"""
                    SELECT m.id, m.source_id, m.sender, m.content, m.occurred_at
                    FROM messages m
                    JOIN sources s ON s.id = m.source_id
                    WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0 AND m.is_media = 0
                      AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                      {cutoff_clause}
                    ORDER BY m.occurred_at ASC, m.line_start ASC
                    LIMIT 250
                    """,
                    m_params,
                )
                msgs = [dict(r) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT db.id, db.source_id, db.heading, db.content, db.recorded_at
                    FROM document_blocks db
                    JOIN sources s ON s.id = db.source_id
                    WHERE db.workspace_id = ?
                      AND (s.current_version_id IS NULL OR db.source_version_id = s.current_version_id)
                    LIMIT 100
                    """,
                    (workspace_id,),
                )
                doc_blocks = [dict(r) for r in cur.fetchall()]

                ent_cutoff = "AND (occurred_at IS NULL OR occurred_at <= ?)" if cutoff_bound else ""
                e_params = [workspace_id, cutoff_bound] if cutoff_bound else [workspace_id]
                cur.execute(
                    f"""
                    SELECT e.*, (SELECT evidence_id FROM entity_mentions em WHERE em.entity_id = e.id LIMIT 1) AS sample_eid
                    FROM entities e
                    WHERE e.workspace_id = ? AND e.merged_into_entity_id IS NULL {ent_cutoff}
                    ORDER BY e.confidence DESC
                    """,
                    e_params,
                )
                entities = [dict(r) for r in cur.fetchall()]

            all_ev_ids: list[str] = []
            sections: list[dict[str, Any]] = []

            # 1. Project Purpose & Terminology
            purpose_items = []
            for db in doc_blocks[:3]:
                eid = ExecutionService._ensure_evidence(workspace_id, db["source_id"], "document_block", db["id"], db["content"])
                all_ev_ids.append(eid)
                purpose_items.append({
                    "label": f"[{db['heading'] or 'Document'}] {db['content'][:150]}",
                    "evidence_ids": [eid],
                    "epistemic_status": "confirmed",
                })
            for m in msgs[:4]:
                if len(m["content"]) > 20:
                    eid = ExecutionService._ensure_evidence(workspace_id, m["source_id"], "message", m["id"], m["content"])
                    all_ev_ids.append(eid)
                    purpose_items.append({
                        "label": f"[{m['sender']}, {m['occurred_at'][:10]}] {m['content'][:140]}",
                        "evidence_ids": [eid],
                        "epistemic_status": "confirmed",
                    })
            if not purpose_items:
                purpose_items.append({
                    "label": "Sparse project sources: no explicit project purpose description found up to cutoff date.",
                    "evidence_ids": [],
                    "epistemic_status": "sparse_insufficient_evidence",
                })
            sections.append({
                "key": "purpose",
                "title": f"Project Purpose & Context ({role_clean})",
                "epistemic_status": "confirmed" if len(msgs) + len(doc_blocks) >= 3 else "sparse_insufficient_evidence",
                "items": purpose_items[:5],
                "evidence_ids": list(dict.fromkeys(eid for it in purpose_items for eid in it["evidence_ids"])),
            })

            # 2. Team Responsibilities
            owner_groups: dict[str, list[str]] = {}
            resp_eids: list[str] = []
            for t in snap_tasks:
                o = t.get("owner_name") or t.get("current_owner_name") or "Unassigned"
                st = t.get("status_value") or t.get("current_status")
                owner_groups.setdefault(o, []).append(f"{t['title']} ({st})")
                if t.get("evidence_id"):
                    resp_eids.append(t["evidence_id"])
                for eid in (t.get("evidence_ids") or [])[:1]:
                    resp_eids.append(eid)
            all_ev_ids.extend(resp_eids)
            resp_items = [
                {
                    "label": f"{owner}: {', '.join(t_list)}",
                    "evidence_ids": resp_eids[:3],
                    "epistemic_status": "unconfirmed" if owner == "Unassigned" else "confirmed",
                }
                for owner, t_list in sorted(owner_groups.items())
            ] or [{"label": "No explicit task responsibilities recorded up to cutoff date.", "evidence_ids": [], "epistemic_status": "sparse_insufficient_evidence"}]
            sections.append({
                "key": "responsibilities",
                "title": "Team & Member Responsibilities",
                "epistemic_status": "confirmed" if snap_tasks else "sparse_insufficient_evidence",
                "items": resp_items,
                "evidence_ids": list(dict.fromkeys(resp_eids[:6])),
            })

            # 3. Confirmed vs Unverified / Proposed Architecture & Terminology
            confirmed_arch = []
            unverified_arch = []
            for ent in entities:
                if ent["entity_type"] in ("Technology", "Service", "API", "ProjectModule"):
                    eids = [ent["sample_eid"]] if ent.get("sample_eid") else []
                    all_ev_ids.extend(eids)
                    entry = {
                        "label": f"[{ent['entity_type']}] {ent['canonical_name']} (status: {ent['status_label']}, validation: {ent['validation_state']})",
                        "evidence_ids": eids,
                        "epistemic_status": "confirmed" if ent["status_label"] in ("confirmed", "implemented") else "inferred_or_unverified",
                    }
                    if ent["status_label"] in ("confirmed", "implemented"):
                        confirmed_arch.append(entry)
                    else:
                        unverified_arch.append(entry)
            arch_items = confirmed_arch[:8] + unverified_arch[:8]
            if not arch_items:
                arch_items = [{"label": "No architecture components or technologies recorded up to cutoff.", "evidence_ids": [], "epistemic_status": "sparse_insufficient_evidence"}]
            sections.append({
                "key": "architecture",
                "title": "Architecture & Terminology (Confirmed vs Proposed/Unverified)",
                "epistemic_status": "confirmed" if confirmed_arch and not unverified_arch else ("mixed_confirmed_and_inferred" if arch_items and arch_items[0]["evidence_ids"] else "inferred_or_unverified"),
                "items": arch_items,
                "evidence_ids": list(dict.fromkeys(eid for it in arch_items for eid in it["evidence_ids"])),
            })

            # 4. Key Decisions & History
            dec_items = []
            for d in snap_decisions:
                st = d.get("status_value") or d.get("current_status")
                txt = d.get("decision_text") or d.get("current_decision_text")
                eids = [d["evidence_id"]] if d.get("evidence_id") else (d.get("evidence_ids") or [])[:2]
                all_ev_ids.extend(eids)
                dec_items.append({
                    "label": f"[{st}] {d['topic']}: {txt[:130]}",
                    "evidence_ids": eids,
                    "epistemic_status": "confirmed" if st == "confirmed" else "inferred_or_unverified",
                })
            sections.append({
                "key": "decisions",
                "title": "Key Decisions & History",
                "epistemic_status": "confirmed" if dec_items else "sparse_insufficient_evidence",
                "items": dec_items or [{"label": "No decisions recorded up to cutoff date.", "evidence_ids": [], "epistemic_status": "sparse_insufficient_evidence"}],
                "evidence_ids": list(dict.fromkeys(eid for it in dec_items for eid in it["evidence_ids"])),
            })

            # 5. Role-Tailored Current Tasks, Blockers & Milestones
            def _role_score(txt: str) -> int:
                toks = set(re.findall(r"[a-z0-9]+", txt.lower()))
                return len(role_toks.intersection(toks))

            sorted_tasks = sorted(snap_tasks, key=lambda t: (-_role_score(t["title"]), t["title"]))
            rt_items = []
            for t in sorted_tasks[:10]:
                st = t.get("status_value") or t.get("current_status")
                ow = t.get("owner_name") or t.get("current_owner_name") or "Unassigned"
                eids = [t["evidence_id"]] if t.get("evidence_id") else (t.get("evidence_ids") or [])[:2]
                all_ev_ids.extend(eids)
                tag = "Role-relevant" if _role_score(t["title"]) > 0 else "Project task"
                rt_items.append({
                    "label": f"[{tag}] {t['title']} — {st} (owner: {ow})",
                    "evidence_ids": eids,
                    "epistemic_status": "confirmed" if ow != "Unassigned" else "unconfirmed",
                })
            for e in dep_data["edges"]:
                if not e["is_removed"] and (not cutoff_bound or e["occurred_at"] <= cutoff_bound):
                    eids = [e["evidence_id"]] if e.get("evidence_id") else []
                    all_ev_ids.extend(eids)
                    rt_items.append({
                        "label": f"[Blocker/Dependency] {e['from_task_title']} {e['dependency_type']} {e['to_task_title']}",
                        "evidence_ids": eids,
                        "epistemic_status": "inferred_or_unverified" if e["is_inferred"] else "confirmed",
                    })
            for m in milestones:
                eids = [m["evidence_id"]] if m.get("evidence_id") else []
                all_ev_ids.extend(eids)
                rt_items.append({
                    "label": f"[Milestone] {m['title']} — target {m['target_date_iso'] or m['target_date_raw'] or 'unknown'} ({m['effective_status']})",
                    "evidence_ids": eids,
                    "epistemic_status": "confirmed" if m["effective_status"] == "completed" else "unconfirmed",
                })
            sections.append({
                "key": "tasks_blockers_milestones",
                "title": f"Role Focus ({role_clean}), Blockers & Milestones",
                "epistemic_status": "mixed_confirmed_and_inferred" if rt_items else "sparse_insufficient_evidence",
                "items": rt_items or [{"label": "No role tasks, blockers, or milestones recorded up to cutoff.", "evidence_ids": [], "epistemic_status": "sparse_insufficient_evidence"}],
                "evidence_ids": list(dict.fromkeys(eid for it in rt_items for eid in it["evidence_ids"])),
            })

            # 6. Open Questions & Knowledge Gaps
            sig_res = SignalService.list_signals(workspace_id, as_of_date=cutoff_date, auto_recompute=False)
            gap_items = [
                {
                    "label": f"[{s['signal_type']}] {s['title']}",
                    "evidence_ids": s["evidence_ids"][:2],
                    "epistemic_status": "inferred_or_unverified",
                }
                for s in sig_res["items"][:6]
            ] or [{"label": "No active open questions or knowledge gaps recorded.", "evidence_ids": [], "epistemic_status": "confirmed"}]
            all_ev_ids.extend(eid for it in gap_items for eid in it["evidence_ids"])
            sections.append({
                "key": "open_questions",
                "title": "Open Questions & Knowledge Gaps",
                "epistemic_status": "inferred_or_unverified",
                "items": gap_items,
                "evidence_ids": list(dict.fromkeys(eid for it in gap_items for eid in it["evidence_ids"])),
            })

            cutoff_suffix = f" (As of {cutoff_date})" if cutoff_date else ""
            report_title = f"New Member Onboarding Brief — {role_clean}{cutoff_suffix}"
            md = cls._render_report_markdown(report_title, sections, provider_notice, inputs)
            report_id = cls._persist_report(
                workspace_id=workspace_id,
                run_id=run_id,
                report_type="onboarding_brief",
                title=report_title,
                content_markdown=md,
                evidence_ids=list(dict.fromkeys(all_ev_ids)),
                inputs_snapshot=inputs,
                sections=sections,
                provider_notice=provider_notice,
                parent_report_id=parent_report_id,
            )
            cls._finish_run(run_id, output_id=report_id)
            return cls.get_report(workspace_id, report_id)
        except Exception as exc:
            cls._finish_run(run_id, error_message=str(exc))
            raise

    @staticmethod
    def _render_report_markdown(
        title: str,
        sections: list[dict[str, Any]],
        provider_notice: str,
        inputs: dict[str, Any],
    ) -> str:
        lines = [f"# {title}", "", f"> {provider_notice}", f"> Inputs snapshot: `{json.dumps(inputs)}`", ""]
        for sec in sections:
            lines.append(f"## {sec['title']} (`{sec['epistemic_status']}`)")
            for item in sec["items"]:
                ev_str = f" *(ev: {', '.join(item['evidence_ids'][:2])})*" if item.get("evidence_ids") else ""
                lines.append(f"- **[{item.get('epistemic_status', 'confirmed')}]** {item['label']}{ev_str}")
                if item.get("suggested_question"):
                    lines.append(f"  - Suggested action/question: {item['suggested_question']}")
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _persist_report(
        workspace_id: str,
        run_id: str,
        report_type: str,
        title: str,
        content_markdown: str,
        evidence_ids: list[str],
        inputs_snapshot: dict[str, Any],
        sections: list[dict[str, Any]],
        provider_notice: str,
        parent_report_id: str | None = None,
    ) -> str:
        report_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        version = 1
        if parent_report_id:
            with get_db() as conn:
                row = conn.execute("SELECT version FROM reports WHERE id = ? AND workspace_id = ?", (parent_report_id, workspace_id)).fetchone()
                if row:
                    version = row["version"] + 1

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO reports (
                    id, workspace_id, report_type, title, content_markdown,
                    evidence_ids_json, schema_version, created_at,
                    run_id, version, parent_report_id, inputs_snapshot_json,
                    sections_json, edited_markdown, provider_notice, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, '1.0', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id, workspace_id, report_type, title, content_markdown,
                    json.dumps(evidence_ids), now, run_id, version, parent_report_id,
                    json.dumps(inputs_snapshot), json.dumps(sections), content_markdown,
                    provider_notice, now,
                ),
            )
        return report_id

    @staticmethod
    def get_report(workspace_id: str, report_id: str) -> dict[str, Any]:
        with get_db() as conn:
            r = conn.execute("SELECT * FROM reports WHERE id = ? AND workspace_id = ?", (report_id, workspace_id)).fetchone()
            if not r:
                raise ValueError(f"Report '{report_id}' not found in workspace '{workspace_id}'.")
            run = conn.execute("SELECT status, provider_mode, started_at, finished_at FROM workflow_runs WHERE id = ?", (r["run_id"],)).fetchone() if r["run_id"] else None
        ev_ids = json.loads(r["evidence_ids_json"] or "[]")
        cits = [cit.model_dump() for eid in ev_ids[:20] if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None]
        return {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "run_id": r["run_id"],
            "run_status": run["status"] if run else "completed",
            "report_type": r["report_type"],
            "title": r["title"],
            "content_markdown": r["content_markdown"],
            "edited_markdown": r["edited_markdown"] or r["content_markdown"],
            "version": r["version"],
            "parent_report_id": r["parent_report_id"],
            "inputs_snapshot": json.loads(r["inputs_snapshot_json"] or "{}"),
            "sections": json.loads(r["sections_json"] or "[]"),
            "evidence_ids": ev_ids,
            "citations": cits,
            "provider_notice": r["provider_notice"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"] or r["created_at"],
        }

    @classmethod
    def list_reports(cls, workspace_id: str, report_type: str | None = None) -> list[dict[str, Any]]:
        with get_db() as conn:
            if report_type:
                rows = conn.execute(
                    "SELECT id FROM reports WHERE workspace_id = ? AND report_type = ? ORDER BY created_at DESC LIMIT 30",
                    (workspace_id, report_type),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id FROM reports WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 30",
                    (workspace_id,),
                ).fetchall()
        return [cls.get_report(workspace_id, r["id"]) for r in rows]

    @classmethod
    def update_report(cls, workspace_id: str, report_id: str, edited_markdown: str, title: str | None = None) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id, title FROM reports WHERE id = ? AND workspace_id = ?", (report_id, workspace_id))
            row = cur.fetchone()
            if not row:
                raise ValueError(f"Report '{report_id}' not found.")
            cur.execute(
                "UPDATE reports SET edited_markdown = ?, title = ?, version = version + 1, updated_at = ? WHERE id = ?",
                (edited_markdown, title or row["title"], now, report_id),
            )
        return cls.get_report(workspace_id, report_id)
