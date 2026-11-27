import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.backend.config import settings
from src.backend.database import get_db
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.execution_service import ExecutionService, OPEN_TASK_STATUSES
from src.backend.services.graph_service import GraphService
from src.backend.services.report_exporter import render_csv_bytes, render_pdf_bytes, save_export_file
from src.backend.services.signal_service import SignalService
from src.backend.services.temporal_service import TemporalService
from src.backend.services.workflow_service import WorkflowService

GENERATOR_VERSION = "report-engine-1.0"

SUPPORTED_REPORT_TYPES = {
    "daily_weekly_pulse",
    "date_range_summary",
    "meeting_recap",
    "project_handover",
    "decision_history",
    "task_ownership",
    "milestone_dependency",
    "technical_architecture",
    "onboarding_brief",
    "meeting_agenda",
}


class ReportService:
    """
    Phase 14 Project Briefings, Handover Reports, Stale Detection & Backend Exports.
    Explicitly separates confirmed facts, unresolved items, conflicts, and labeled suggestions.
    """

    @staticmethod
    def _create_report_job(workspace_id: str, report_type: str, total_steps: int = 4) -> str:
        job_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO report_jobs (
                    id, workspace_id, report_type, status, total_steps, completed_steps, current_step, started_at
                ) VALUES (?, ?, ?, 'queued', ?, 0, 'queued', ?)
                """,
                (job_id, workspace_id, report_type, total_steps, now),
            )
        return job_id

    @staticmethod
    def _advance_job(job_id: str, completed_steps: int, current_step: str, status: str = "running") -> None:
        with get_db() as conn:
            conn.execute(
                "UPDATE report_jobs SET status = ?, completed_steps = ?, current_step = ? WHERE id = ?",
                (status, completed_steps, current_step, job_id),
            )

    @staticmethod
    def _finish_job(job_id: str, report_id: str | None = None, error_message: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            if error_message:
                conn.execute(
                    "UPDATE report_jobs SET status = 'failed', current_step = 'failed', error_message = ?, finished_at = ? WHERE id = ?",
                    (error_message, now, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE report_jobs
                    SET status = 'completed', report_id = ?, completed_steps = total_steps, current_step = 'completed', finished_at = ?
                    WHERE id = ?
                    """,
                    (report_id, now, job_id),
                )

    @staticmethod
    def get_report_job(workspace_id: str, job_id: str) -> dict[str, Any]:
        with get_db() as conn:
            row = conn.execute("SELECT * FROM report_jobs WHERE id = ? AND workspace_id = ?", (job_id, workspace_id)).fetchone()
            if not row:
                raise ValueError(f"Report job '{job_id}' not found in workspace '{workspace_id}'.")
        d = dict(row)
        total = max(1, d["total_steps"])
        d["progress_pct"] = round(100 * d["completed_steps"] / total)
        return d

    @staticmethod
    def list_report_jobs(workspace_id: str) -> list[dict[str, Any]]:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM report_jobs WHERE workspace_id = ? ORDER BY started_at DESC LIMIT 30",
                (workspace_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["progress_pct"] = round(100 * d["completed_steps"] / max(1, d["total_steps"]))
            out.append(d)
        return out

    @staticmethod
    def _collect_data_snapshot(workspace_id: str, source_ids: list[str] | None = None) -> dict[str, Any]:
        with get_db() as conn:
            cur = conn.cursor()
            if source_ids:
                ph = ",".join("?" for _ in source_ids)
                cur.execute(
                    f"SELECT id, filename, version, updated_at FROM sources WHERE workspace_id = ? AND id IN ({ph})",
                    [workspace_id, *source_ids],
                )
            else:
                cur.execute("SELECT id, filename, version, updated_at FROM sources WHERE workspace_id = ?", (workspace_id,))
            sources = [dict(r) for r in cur.fetchall()]
            msg_cnt = cur.execute("SELECT COUNT(*) FROM messages WHERE workspace_id = ? AND is_deleted = 0", (workspace_id,)).fetchone()[0]
            blk_cnt = cur.execute("SELECT COUNT(*) FROM document_blocks WHERE workspace_id = ?", (workspace_id,)).fetchone()[0]
            te_cnt = cur.execute("SELECT COUNT(*) FROM task_events WHERE workspace_id = ?", (workspace_id,)).fetchone()[0]
            de_cnt = cur.execute("SELECT COUNT(*) FROM decision_events WHERE workspace_id = ?", (workspace_id,)).fetchone()[0]

        max_src_updated = max((s["updated_at"] for s in sources), default=None)
        return {
            "source_scope": [{"source_id": s["id"], "filename": s["filename"], "version": s["version"]} for s in sources],
            "source_count": len(sources),
            "max_source_updated_at": max_src_updated,
            "message_count": msg_cnt,
            "block_count": blk_cnt,
            "task_event_count": te_cnt,
            "decision_event_count": de_cnt,
        }

    @staticmethod
    def _compute_staleness(workspace_id: str, generated_at: str, snapshot: dict[str, Any]) -> tuple[bool, str | None]:
        cur_snap = ReportService._collect_data_snapshot(workspace_id)
        if not snapshot:
            return False, None
        reasons = []
        if cur_snap["source_count"] != snapshot.get("source_count"):
            reasons.append("new or removed sources")
        if (cur_snap["max_source_updated_at"] or "") > (snapshot.get("max_source_updated_at") or ""):
            reasons.append("source content updated")
        if cur_snap["task_event_count"] > snapshot.get("task_event_count", 0):
            reasons.append("new task events/corrections")
        if cur_snap["decision_event_count"] > snapshot.get("decision_event_count", 0):
            reasons.append("new decision updates")
        if cur_snap["message_count"] != snapshot.get("message_count", 0) or cur_snap["block_count"] != snapshot.get("block_count", 0):
            reasons.append("source record count changed")

        if reasons:
            return True, f"Report may be stale ({', '.join(reasons)} after {generated_at[:19]}Z). Regenerate to refresh."
        return False, None

    @classmethod
    def generate_report(
        cls,
        workspace_id: str,
        report_type: str,
        title: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        cutoff_date: str | None = None,
        source_ids: list[str] | None = None,
        role: str = "General Contributor",
        period_days: int = 7,
        parent_report_id: str | None = None,
    ) -> dict[str, Any]:
        if report_type not in SUPPORTED_REPORT_TYPES:
            raise ValueError(f"Unsupported report_type '{report_type}'. Allowed: {', '.join(sorted(SUPPORTED_REPORT_TYPES))}.")

        if report_type == "onboarding_brief":
            res = WorkflowService.generate_onboarding_brief(
                workspace_id=workspace_id,
                role=role,
                cutoff_date=cutoff_date,
                parent_report_id=parent_report_id,
            )
            return cls.get_report(workspace_id, res["id"])

        job_id = cls._create_report_job(workspace_id, report_type, total_steps=4)
        inputs = {
            "report_type": report_type,
            "title": title,
            "start_date": start_date,
            "end_date": end_date,
            "cutoff_date": cutoff_date,
            "source_ids": source_ids or [],
            "role": role,
            "period_days": period_days,
        }

        try:
            # Step 1: Collecting workspace sources & snapshot
            cls._advance_job(job_id, 1, "collecting_sources")
            ExecutionService.sync_execution_intelligence(workspace_id)
            snapshot = cls._collect_data_snapshot(workspace_id, source_ids=source_ids)

            effective_end = end_date or cutoff_date
            if not start_date and report_type == "daily_weekly_pulse":
                ref_dt = datetime.now(timezone.utc)
                start_date = (ref_dt - timedelta(days=period_days)).date().isoformat()
                if not effective_end:
                    effective_end = ref_dt.date().isoformat()

            def _in_window(ts: str | None) -> bool:
                if not ts:
                    return True
                if start_date and ts < start_date:
                    return False
                if effective_end:
                    eb = f"{effective_end[:10]}T23:59:59" if len(effective_end) == 10 else effective_end
                    if ts > eb:
                        return False
                return True

            # Step 2: Aggregating canonical state & evidence
            cls._advance_job(job_id, 2, "aggregating_state")
            if cutoff_date and report_type not in ("daily_weekly_pulse", "date_range_summary"):
                snap = TemporalService.reconstruct_state_as_of(workspace_id, cutoff_date)
                tasks = snap["tasks"]
                decisions = snap["decisions"]
            else:
                tasks = [t.model_dump() for t in CanonicalRepository.list_tasks(workspace_id)]
                decisions = [d.model_dump() for d in CanonicalRepository.list_decisions(workspace_id)]

            milestones = ExecutionService.list_milestones(workspace_id, as_of_date=effective_end, auto_sync=False)
            dep_data = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)
            sig_res = SignalService.list_signals(workspace_id, as_of_date=effective_end, auto_recompute=True)

            with get_db() as conn:
                cur = conn.cursor()
                src_filter_m = f"AND m.source_id IN ({','.join('?' for _ in source_ids)})" if source_ids else ""
                m_params = [workspace_id, *(source_ids or [])]
                cur.execute(
                    f"""
                    SELECT m.id, m.source_id, m.sender, m.content, m.occurred_at, s.filename
                    FROM messages m
                    JOIN sources s ON s.id = m.source_id
                    WHERE m.workspace_id = ? AND m.is_system = 0 AND m.is_deleted = 0 AND m.is_media = 0
                      AND (s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)
                      {src_filter_m}
                    ORDER BY m.occurred_at ASC, m.line_start ASC
                    """,
                    m_params,
                )
                msgs = [m for m in (dict(r) for r in cur.fetchall()) if _in_window(m["occurred_at"])]

                src_filter_b = f"AND db.source_id IN ({','.join('?' for _ in source_ids)})" if source_ids else ""
                b_params = [workspace_id, *(source_ids or [])]
                cur.execute(
                    f"""
                    SELECT db.id, db.source_id, db.heading, db.content, db.recorded_at, s.filename
                    FROM document_blocks db
                    JOIN sources s ON s.id = db.source_id
                    WHERE db.workspace_id = ?
                      AND (s.current_version_id IS NULL OR db.source_version_id = s.current_version_id)
                      {src_filter_b}
                    """,
                    b_params,
                )
                doc_blocks = [dict(r) for r in cur.fetchall()]

            # Filter tasks/decisions/milestones by source scope or date window when requested
            tasks_in_scope = [t for t in tasks if _in_window(t.get("occurred_at"))]
            decs_in_scope = [d for d in decisions if _in_window(d.get("occurred_at"))]

            # Step 3: Rendering confirmed facts, unresolved items, conflicts, tables & labeled suggestions
            cls._advance_job(job_id, 3, "rendering_sections")
            confirmed_facts: list[dict[str, Any]] = []
            unresolved_items: list[dict[str, Any]] = []
            conflicts: list[dict[str, Any]] = []
            recommendations: list[dict[str, Any]] = []
            tables: list[dict[str, Any]] = []
            all_ev_ids: list[str] = []

            def _t_eids(t_obj: dict) -> list[str]:
                if t_obj.get("evidence_ids"):
                    return list(t_obj["evidence_ids"])[:2]
                return [t_obj["evidence_id"]] if t_obj.get("evidence_id") else []

            if report_type in ("task_ownership", "project_handover", "daily_weekly_pulse", "date_range_summary", "milestone_dependency"):
                task_rows = []
                for t in tasks_in_scope:
                    st = t.get("current_status") or t.get("status_value") or "unknown"
                    ow = t.get("current_owner_name") or t.get("owner_name") or "Unassigned"
                    eids = _t_eids(t)
                    all_ev_ids.extend(eids)
                    task_rows.append({
                        "Task": t["title"],
                        "Status": st,
                        "Owner": ow,
                        "TargetDate": t.get("commitment_date") or "unrecorded",
                        "EvidenceID": eids[0] if eids else "missing",
                    })
                    if t.get("has_conflict"):
                        conflicts.append({"label": f"Task conflict: {t['title']} — {t.get('conflict_notes') or 'contradictory claims'}", "evidence_ids": eids})
                    elif st in ("completed", "assigned", "in_progress") and ow != "Unassigned":
                        confirmed_facts.append({"label": f"Task '{t['title']}' ({st}, owner: {ow})", "evidence_ids": eids})
                    else:
                        unresolved_items.append({"label": f"Open/unconfirmed task '{t['title']}' ({st}, owner: {ow})", "evidence_ids": eids})
                if task_rows:
                    tables.append({"name": "Tasks", "columns": ["Task", "Status", "Owner", "TargetDate", "EvidenceID"], "rows": task_rows})

            if report_type in ("decision_history", "project_handover", "daily_weekly_pulse", "date_range_summary"):
                dec_rows = []
                for d in decs_in_scope:
                    st = d.get("current_status") or d.get("status_value") or "unknown"
                    txt = d.get("current_decision_text") or d.get("decision_text") or ""
                    eids = _t_eids(d)
                    all_ev_ids.extend(eids)
                    dec_rows.append({"Topic": d["topic"], "Status": st, "Decision": txt[:90], "OccurredAt": (d.get("occurred_at") or "")[:10], "EvidenceID": eids[0] if eids else "missing"})
                    if d.get("has_conflict"):
                        conflicts.append({"label": f"Conflicting decision on '{d['topic']}': {txt[:100]}", "evidence_ids": eids})
                    elif st == "confirmed":
                        confirmed_facts.append({"label": f"Confirmed decision [{d['topic']}]: {txt[:110]}", "evidence_ids": eids})
                    elif st == "superseded":
                        confirmed_facts.append({"label": f"Superseded historical decision [{d['topic']}]: {txt[:100]}", "evidence_ids": eids})
                    else:
                        unresolved_items.append({"label": f"Unresolved decision [{d['topic']}] ({st}): {txt[:100]}", "evidence_ids": eids})
                if dec_rows:
                    tables.append({"name": "Decisions", "columns": ["Topic", "Status", "Decision", "OccurredAt", "EvidenceID"], "rows": dec_rows})

            if report_type in ("milestone_dependency", "project_handover", "daily_weekly_pulse"):
                ms_rows = []
                for m in milestones:
                    eid = m.get("evidence_id")
                    if eid:
                        all_ev_ids.append(eid)
                    ms_rows.append({
                        "Milestone": m["title"],
                        "Status": m["effective_status"],
                        "PlannedDate": m.get("target_date_iso") or m.get("target_date_raw") or "unknown",
                        "ActualDate": m.get("actual_date_iso") or "unconfirmed",
                        "EvidenceID": eid or "missing",
                    })
                    if m["effective_status"] == "completed":
                        confirmed_facts.append({"label": f"Milestone completed: {m['title']} (actual: {m.get('actual_date_iso') or 'recorded'})", "evidence_ids": [eid] if eid else []})
                    else:
                        unresolved_items.append({"label": f"Milestone '{m['title']}': {m['effective_status']} — {m.get('status_note', '')}", "evidence_ids": [eid] if eid else []})
                if ms_rows:
                    tables.append({"name": "Milestones", "columns": ["Milestone", "Status", "PlannedDate", "ActualDate", "EvidenceID"], "rows": ms_rows})

                dep_rows = []
                for e in dep_data["edges"]:
                    if e["is_removed"]:
                        continue
                    eid = e.get("evidence_id")
                    if eid:
                        all_ev_ids.append(eid)
                    dep_rows.append({
                        "Upstream": e["from_task_title"],
                        "Relation": e["dependency_type"],
                        "Downstream": e["to_task_title"],
                        "Certainty": "inferred" if e["is_inferred"] else "explicit",
                        "EvidenceID": eid or "missing",
                    })
                    bucket = unresolved_items if e["is_inferred"] else confirmed_facts
                    bucket.append({"label": f"Dependency ({'inferred' if e['is_inferred'] else 'explicit'}): {e['from_task_title']} {e['dependency_type']} {e['to_task_title']}", "evidence_ids": [eid] if eid else []})
                if dep_rows:
                    tables.append({"name": "Dependencies", "columns": ["Upstream", "Relation", "Downstream", "Certainty", "EvidenceID"], "rows": dep_rows})
                if dep_data["has_cycles"]:
                    for cyc in dep_data["cycles"]:
                        conflicts.append({"label": cyc["message"], "evidence_ids": []})

            if report_type == "meeting_recap":
                # Only explicit meeting notes / meeting-tagged messages — NEVER invent attendance or action items
                recap_msgs = [
                    m for m in msgs
                    if any(k in m["content"].lower() for k in ("meet", "agenda", "action", "decided", "final", "blocked", "split", "notes"))
                ] + [
                    b for b in doc_blocks
                    if any(k in f"{b.get('heading') or ''} {b['content']}".lower() for k in ("meeting", "notes", "minutes", "action item", "recap"))
                ]
                for item in recap_msgs[:25]:
                    is_doc = "heading" in item
                    eid = ExecutionService._ensure_evidence(
                        workspace_id, item["source_id"], "document_block" if is_doc else "message", item["id"], item["content"]
                    )
                    all_ev_ids.append(eid)
                    who = item.get("filename") if is_doc else (item.get("sender") or item.get("filename"))
                    confirmed_facts.append({"label": f"[{who}] {item['content'][:160]}", "evidence_ids": [eid]})

            if report_type in ("technical_architecture", "project_handover"):
                GraphService.extract_workspace_graph(workspace_id, force=True)
                arch = GraphService.get_architecture_overview(workspace_id)
                arch_rows = []
                for ent in arch["entities"]:
                    if ent["entity_type"] in ("Technology", "Service", "API", "ProjectModule", "Risk"):
                        with get_db() as conn:
                            erow = conn.execute("SELECT evidence_id FROM entity_mentions WHERE entity_id = ? LIMIT 1", (ent["id"],)).fetchone()
                        eid = erow["evidence_id"] if erow else None
                        if eid:
                            all_ev_ids.append(eid)
                        arch_rows.append({"Component": ent["canonical_name"], "Type": ent["entity_type"], "Status": ent["status_label"], "Validation": ent["validation_state"], "EvidenceID": eid or "missing"})
                        if ent["status_label"] in ("confirmed", "implemented"):
                            confirmed_facts.append({"label": f"[{ent['entity_type']}] {ent['canonical_name']} ({ent['status_label']})", "evidence_ids": [eid] if eid else []})
                        else:
                            unresolved_items.append({"label": f"[{ent['entity_type']}] {ent['canonical_name']} ({ent['status_label']} / {ent['validation_state']})", "evidence_ids": [eid] if eid else []})
                if arch_rows:
                    tables.append({"name": "Architecture", "columns": ["Component", "Type", "Status", "Validation", "EvidenceID"], "rows": arch_rows})

            # Labeled suggestions ONLY from active unresolved/conflict signals (never stated as source facts!)
            for sig in sig_res["items"][:8]:
                recommendations.append({
                    "label": f"[Suggestion — not a source fact] {sig['recommended_next_action']} (Trigger: {sig['title']})",
                    "evidence_ids": sig["evidence_ids"][:2],
                    "is_suggestion": True,
                })

            missing_note = None
            if not confirmed_facts and not unresolved_items and not conflicts:
                missing_note = (
                    "Empty period or insufficient source evidence: no matching records were found in the reviewed "
                    "project sources for the selected workspace, date range, or source scope."
                )

            sections = [
                {"key": "confirmed_facts", "title": "Confirmed Facts (Source-Backed)", "epistemic_status": "confirmed", "items": confirmed_facts or [{"label": missing_note or "No confirmed facts matched this scope.", "evidence_ids": [], "epistemic_status": "sparse_insufficient_evidence"}], "evidence_ids": []},
                {"key": "unresolved_items", "title": "Unresolved, Unassigned & Unverified Items", "epistemic_status": "unconfirmed", "items": unresolved_items or [{"label": "No unresolved items in selected scope.", "evidence_ids": [], "epistemic_status": "confirmed"}], "evidence_ids": []},
                {"key": "conflicts", "title": "Detected Conflicts & Contradictions", "epistemic_status": "conflicted", "items": conflicts or [{"label": "No active conflicts detected.", "evidence_ids": [], "epistemic_status": "confirmed"}], "evidence_ids": []},
                {"key": "recommendations", "title": "Suggested Next Actions (Suggestions Only — Not Source Facts)", "epistemic_status": "suggestion", "items": recommendations or [{"label": "[Suggestion — not a source fact] Continue monitoring newly ingested sources.", "evidence_ids": [], "is_suggestion": True}], "evidence_ids": []},
            ]

            default_titles = {
                "daily_weekly_pulse": f"Project Pulse Briefing ({start_date or 'All'} to {effective_end or 'Now'})",
                "date_range_summary": f"Date-Range Summary ({start_date or 'Start'} to {effective_end or 'End'})",
                "meeting_recap": "Meeting Recap & Explicit Action Items",
                "project_handover": "Project Handover Briefing",
                "decision_history": "Decision History & Change Report",
                "task_ownership": "Task Ownership & Open-Work Report",
                "milestone_dependency": "Milestones & Dependency Report",
                "technical_architecture": "Technical Architecture Brief",
            }
            rep_title = title or default_titles.get(report_type, report_type.replace("_", " ").title())
            md = cls._render_phase14_markdown(rep_title, sections, tables, snapshot, inputs, missing_note)

            # Step 4: Persisting report & job completion
            cls._advance_job(job_id, 4, "persisting_report")
            report_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()
            version = 1
            if parent_report_id:
                with get_db() as conn:
                    prow = conn.execute("SELECT version FROM reports WHERE id = ? AND workspace_id = ?", (parent_report_id, workspace_id)).fetchone()
                    if prow:
                        version = prow["version"] + 1

            unique_eids = list(dict.fromkeys(all_ev_ids))
            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO reports (
                        id, workspace_id, report_type, title, content_markdown,
                        evidence_ids_json, schema_version, created_at,
                        run_id, version, parent_report_id, inputs_snapshot_json,
                        sections_json, edited_markdown, provider_notice, updated_at,
                        source_scope_json, date_range_start, date_range_end, cutoff_date,
                        generator_version, data_snapshot_json, status, tables_json,
                        recommendations_json, missing_evidence_note
                    ) VALUES (?, ?, ?, ?, ?, ?, '1.0', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?)
                    """,
                    (
                        report_id, workspace_id, report_type, rep_title, md,
                        json.dumps(unique_eids), now,
                        None, version, parent_report_id, json.dumps(inputs),
                        json.dumps(sections), md, "Generated strictly from workspace canonical evidence.", now,
                        json.dumps(snapshot["source_scope"]), start_date, effective_end, cutoff_date,
                        GENERATOR_VERSION, json.dumps(snapshot), json.dumps(tables),
                        json.dumps(recommendations), missing_note,
                    ),
                )
            cls._finish_job(job_id, report_id=report_id)
            rep_out = cls.get_report(workspace_id, report_id)
            rep_out["job"] = cls.get_report_job(workspace_id, job_id)
            return rep_out
        except Exception as exc:
            cls._finish_job(job_id, error_message=str(exc))
            raise

    @staticmethod
    def _render_phase14_markdown(
        title: str,
        sections: list[dict[str, Any]],
        tables: list[dict[str, Any]],
        snapshot: dict[str, Any],
        inputs: dict[str, Any],
        missing_note: str | None,
    ) -> str:
        lines = [
            f"# {title}",
            "",
            f"> Generator: `{GENERATOR_VERSION}` | Sources in scope: {snapshot['source_count']} | Messages: {snapshot['message_count']} | Doc blocks: {snapshot['block_count']}",
            "",
        ]
        if missing_note:
            lines.extend([f"> **Missing Evidence Notice:** {missing_note}", ""])

        for sec in sections:
            lines.append(f"## {sec['title']}")
            for it in sec["items"]:
                ev_str = f" *(ev: {', '.join(it.get('evidence_ids', [])[:3])})*" if it.get("evidence_ids") else ""
                lines.append(f"- {it['label']}{ev_str}")
            lines.append("")

        for tbl in tables:
            cols = tbl["columns"]
            lines.append(f"## Table: {tbl['name']}")
            lines.append("| " + " | ".join(cols) + " |")
            lines.append("| " + " | ".join("---" for _ in cols) + " |")
            for row in tbl["rows"]:
                lines.append("| " + " | ".join(str(row.get(c, "")).replace("|", "/") for c in cols) + " |")
            lines.append("")
        return "\n".join(lines)

    @classmethod
    def get_report(cls, workspace_id: str, report_id: str) -> dict[str, Any]:
        with get_db() as conn:
            r = conn.execute(
                "SELECT * FROM reports WHERE id = ? AND workspace_id = ? AND COALESCE(status, 'completed') != 'deleted'",
                (report_id, workspace_id),
            ).fetchone()
            if not r:
                raise ValueError(f"Report '{report_id}' not found in workspace '{workspace_id}'.")
            exports = [
                dict(ex) for ex in conn.execute(
                    "SELECT id, format, filename, file_size, content_hash, report_version, created_at FROM report_exports WHERE report_id = ? AND workspace_id = ? ORDER BY created_at DESC",
                    (report_id, workspace_id),
                ).fetchall()
            ]
        d = dict(r)
        ev_ids = json.loads(d.get("evidence_ids_json") or "[]")
        cits = [cit.model_dump() for eid in ev_ids[:25] if (cit := EvidenceRepository.resolve_citation(workspace_id, eid)) is not None]
        snapshot = json.loads(d.get("data_snapshot_json") or "{}")
        is_stale, stale_reason = cls._compute_staleness(workspace_id, d["created_at"], snapshot)
        return {
            "id": d["id"],
            "workspace_id": d["workspace_id"],
            "run_id": d.get("run_id"),
            "run_status": d.get("status") or "completed",
            "report_type": d["report_type"],
            "title": d["title"],
            "content_markdown": d["content_markdown"],
            "edited_markdown": d.get("edited_markdown") or d["content_markdown"],
            "version": d.get("version") or 1,
            "parent_report_id": d.get("parent_report_id"),
            "inputs_snapshot": json.loads(d.get("inputs_snapshot_json") or "{}"),
            "source_scope": json.loads(d.get("source_scope_json") or "[]"),
            "date_range_start": d.get("date_range_start"),
            "date_range_end": d.get("date_range_end"),
            "cutoff_date": d.get("cutoff_date"),
            "generator_version": d.get("generator_version") or GENERATOR_VERSION,
            "schema_version": d.get("schema_version") or "1.0",
            "data_snapshot": snapshot,
            "status": d.get("status") or "completed",
            "sections": json.loads(d.get("sections_json") or "[]"),
            "tables": json.loads(d.get("tables_json") or "[]"),
            "recommendations": json.loads(d.get("recommendations_json") or "[]"),
            "missing_evidence_note": d.get("missing_evidence_note"),
            "evidence_ids": ev_ids,
            "citations": cits,
            "provider_notice": d.get("provider_notice"),
            "created_at": d["created_at"],
            "generated_at": d["created_at"],
            "updated_at": d.get("updated_at") or d["created_at"],
            "is_stale": is_stale,
            "stale_warning": stale_reason,
            "exports": exports,
        }

    @classmethod
    def list_reports(
        cls,
        workspace_id: str,
        report_type: str | None = None,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["workspace_id = ?", "COALESCE(status, 'completed') != 'deleted'"]
        params: list[Any] = [workspace_id]
        if not include_archived:
            clauses.append("COALESCE(status, 'completed') != 'archived'")
        if report_type:
            clauses.append("report_type = ?")
            params.append(report_type)
        with get_db() as conn:
            rows = conn.execute(
                f"SELECT id FROM reports WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT 50",
                params,
            ).fetchall()
        return [cls.get_report(workspace_id, r["id"]) for r in rows]

    @classmethod
    def regenerate_report(cls, workspace_id: str, report_id: str) -> dict[str, Any]:
        orig = cls.get_report(workspace_id, report_id)
        inp = orig["inputs_snapshot"] or {}
        return cls.generate_report(
            workspace_id=workspace_id,
            report_type=orig["report_type"],
            title=inp.get("title") or orig["title"],
            start_date=inp.get("start_date") or orig["date_range_start"],
            end_date=inp.get("end_date") or orig["date_range_end"],
            cutoff_date=inp.get("cutoff_date") or orig["cutoff_date"],
            source_ids=inp.get("source_ids") or None,
            role=inp.get("role") or "General Contributor",
            period_days=inp.get("period_days") or 7,
            parent_report_id=orig["id"],
        )

    @classmethod
    def create_export(cls, workspace_id: str, report_id: str, fmt: str = "md") -> dict[str, Any]:
        fmt_low = fmt.lower()
        if fmt_low not in ("md", "pdf", "csv"):
            raise ValueError(f"Unsupported export format '{fmt}'. Supported: md, pdf, csv.")
        rep = cls.get_report(workspace_id, report_id)
        md_text = rep["edited_markdown"]

        if fmt_low == "md":
            content_bytes = md_text.encode("utf-8")
        elif fmt_low == "pdf":
            meta_lines = [
                f"Workspace: {workspace_id} | Report Type: {rep['report_type']} | Version: v{rep['version']}",
                f"Generated At: {rep['generated_at']} | Generator: {rep['generator_version']}",
                f"Date Scope: {rep['date_range_start'] or 'Start'} to {rep['date_range_end'] or rep['cutoff_date'] or 'Latest'} | Evidence IDs: {len(rep['evidence_ids'])}",
            ]
            content_bytes = render_pdf_bytes(rep["title"], meta_lines, md_text)
        else:
            content_bytes = render_csv_bytes(rep["tables"], rep["title"])

        ws_dir = settings.DATA_DIR / "workspaces" / workspace_id
        saved = save_export_file(ws_dir, report_id, rep["version"], fmt_low, content_bytes)
        export_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO report_exports (
                    id, workspace_id, report_id, report_version, format, filename,
                    file_path, file_size, content_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    export_id, workspace_id, report_id, rep["version"], fmt_low,
                    saved["filename"], saved["file_path"], saved["file_size"], saved["content_hash"], now,
                ),
            )
        return {
            "id": export_id,
            "report_id": report_id,
            "format": fmt_low,
            **saved,
            "created_at": now,
            "download_url": f"/api/workspaces/{workspace_id}/reports/{report_id}/exports/{export_id}/download",
        }

    @staticmethod
    def get_export_file(workspace_id: str, report_id: str, export_id: str) -> tuple[dict[str, Any], bytes]:
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM report_exports WHERE id = ? AND report_id = ? AND workspace_id = ?",
                (export_id, report_id, workspace_id),
            ).fetchone()
            if not row:
                raise ValueError(f"Export '{export_id}' not found in this workspace.")
        fpath = Path(row["file_path"])
        if not fpath.exists():
            raise ValueError("Export file missing on storage disk.")
        return dict(row), fpath.read_bytes()

    @classmethod
    def archive_report(cls, workspace_id: str, report_id: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE reports SET status = 'archived', updated_at = ? WHERE id = ? AND workspace_id = ?",
                (now, report_id, workspace_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Report not found.")
        with get_db() as conn:
            r = dict(conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone())
        return {"id": r["id"], "status": r["status"], "updated_at": r["updated_at"]}

    @staticmethod
    def delete_report(workspace_id: str, report_id: str) -> bool:
        """Deletes report and its export files ONLY; NEVER touches source data, messages, or evidence."""
        with get_db() as conn:
            cur = conn.cursor()
            ex_rows = cur.execute(
                "SELECT file_path FROM report_exports WHERE report_id = ? AND workspace_id = ?",
                (report_id, workspace_id),
            ).fetchall()
            cur.execute("DELETE FROM report_exports WHERE report_id = ? AND workspace_id = ?", (report_id, workspace_id))
            cur.execute("DELETE FROM reports WHERE id = ? AND workspace_id = ?", (report_id, workspace_id))
            deleted = cur.rowcount > 0
        if deleted:
            for ex in ex_rows:
                try:
                    p = Path(ex["file_path"])
                    if p.exists():
                        p.unlink()
                except Exception:
                    pass
        return deleted
