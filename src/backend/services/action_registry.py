import importlib
from datetime import datetime, timezone
from typing import Any

from fastapi import Request

from src.backend.config import settings
from src.backend.database import get_db
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.document_compare_service import DocumentCompareService
from src.backend.services.execution_service import ExecutionService
from src.backend.services.report_service import ReportService
from src.backend.services.signal_service import SignalService
from src.backend.services.workflow_service import WorkflowService

ACTION_DEFINITIONS: list[dict[str, Any]] = [
    {
        "id": "suggest_reply",
        "label": "Suggest Reply",
        "description": "Draft an editable grounded reply without sending any message automatically.",
        "target_tab": "workflows",
        "commands": ["/reply", "suggest reply", "draft a reply", "draft reply", "smart reply"],
    },
    {
        "id": "prepare_meeting",
        "label": "Prepare Meeting",
        "description": "Generate an evidence-linked meeting agenda separating confirmed and inferred attendees.",
        "target_tab": "workflows",
        "commands": ["/agenda", "prepare meeting", "meeting agenda", "meeting prep"],
    },
    {
        "id": "find_risks",
        "label": "Find Risks",
        "description": "List active evidence-backed blockers, conflicts, passed dates, and unassigned risks.",
        "target_tab": "overview",
        "commands": ["/risks", "find risks", "what are the risks", "show risks", "project risks"],
    },
    {
        "id": "find_knowledge_gaps",
        "label": "Find Knowledge Gaps",
        "description": "Identify missing owners, missing due dates, unanswered questions, and undocumented references.",
        "target_tab": "overview",
        "commands": ["/gaps", "find knowledge gaps", "knowledge gaps", "what is missing", "missing info"],
    },
    {
        "id": "compare_documents",
        "label": "Compare Documents",
        "description": "Compare latest ingested documents or versions side-by-side.",
        "target_tab": "documents",
        "commands": ["/compare", "compare documents", "compare docs", "document diff"],
    },
    {
        "id": "generate_onboarding",
        "label": "Generate Onboarding",
        "description": "Create a role-tailored onboarding brief separating confirmed from proposed context.",
        "target_tab": "workflows",
        "commands": ["/onboard", "generate onboarding", "onboarding brief", "onboard new"],
    },
    {
        "id": "generate_report",
        "label": "Generate Handover / Report",
        "description": "Generate and save a persisted handover report ready for MD/PDF/CSV export.",
        "target_tab": "reports",
        "commands": ["/report", "generate handover", "generate report", "handover report", "project handover"],
    },
    {
        "id": "show_dependencies",
        "label": "Show Dependencies",
        "description": "Inspect directed task dependency chains, blockers, and cycle warnings.",
        "target_tab": "dependencies",
        "commands": ["/dependencies", "show dependencies", "dependency graph", "task dependencies"],
    },
    {
        "id": "show_timeline",
        "label": "Show Timeline",
        "description": "Inspect ordered project events and timeline changes across sources.",
        "target_tab": "timeline",
        "commands": ["/timeline", "show timeline", "full timeline", "project timeline"],
    },
]

RISK_SIGNAL_TYPES = {
    "task_explicitly_unassigned",
    "conflicting_owner_or_deadline",
    "blocked_task_chain",
    "target_date_passed_unconfirmed",
    "unconfirmed_commitment",
    "conflicting_or_reversed_decision",
    "milestone_at_risk_prerequisites",
    "stale_source_data",
}

GAP_SIGNAL_TYPES = {
    "task_missing_metadata",
    "undocumented_repeated_reference",
    "unanswered_question_or_request",
}


class ActionRegistry:
    """Central registry unifying universal chat commands and UI quick actions onto identical backend services."""

    @staticmethod
    def list_actions() -> list[dict[str, Any]]:
        return ACTION_DEFINITIONS

    @staticmethod
    def match_command(text: str) -> str | None:
        low = (text or "").lower().strip()
        for act in ACTION_DEFINITIONS:
            if any(low.startswith(cmd) or low == cmd for cmd in act["commands"]):
                return act["id"]
        # Additional natural phrasings for quick actions
        if "knowledge gap" in low or "knowledge gaps" in low:
            return "find_knowledge_gaps"
        if "find risk" in low or "show risk" in low or "active risks" in low:
            return "find_risks"
        if "compare document" in low or "compare versions" in low:
            return "compare_documents"
        if "handover report" in low or "generate handover" in low or "generate report" in low:
            return "generate_report"
        if "show dependenc" in low or "all dependenc" in low:
            return "show_dependencies"
        if "show full timeline" in low or "show timeline" in low:
            return "show_timeline"
        return None

    @classmethod
    def execute_action(
        cls,
        workspace_id: str,
        action_id: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        p = params or {}
        defn = next((a for a in ACTION_DEFINITIONS if a["id"] == action_id), None)
        if not defn:
            raise ValueError(f"Unknown action '{action_id}'.")

        if action_id == "suggest_reply":
            draft = WorkflowService.generate_reply_draft(
                workspace_id=workspace_id,
                target_type=p.get("target_type", "custom"),
                target_id=p.get("target_id"),
                target_text=p.get("target_text") or p.get("question") or "project status update",
                intent=p.get("intent", "clarify"),
                tone=p.get("tone", "concise_professional"),
                length_pref=p.get("length_pref", "medium"),
                language=p.get("language", "en"),
            )
            summary = f"Smart Reply Draft saved (v{draft['version']}, NOT sent automatically):\n\n{draft['draft_text']}"
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "PARTIAL" if (draft["insufficient_context"] or draft["contradictions"]) else "SUPPORTED",
                "summary": summary,
                "evidence_ids": draft["evidence_ids"][:8],
                "missing_information": draft["uncertain_points"],
                "data": draft,
            }

        if action_id == "prepare_meeting":
            rep = WorkflowService.generate_meeting_agenda(
                workspace_id=workspace_id,
                title=p.get("title"),
                meeting_datetime=p.get("meeting_datetime"),
                topics=p.get("topics") or [],
                participants=p.get("participants") or [],
                start_date=p.get("start_date"),
                end_date=p.get("end_date"),
            )
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED" if rep["evidence_ids"] else "PARTIAL",
                "summary": f"Meeting Agenda generated & saved ({rep['title']}):\n\n{rep['content_markdown'][:1200]}",
                "evidence_ids": rep["evidence_ids"][:8],
                "missing_information": [],
                "data": rep,
            }

        if action_id == "generate_onboarding":
            role_val = p.get("role") or "General Contributor"
            rep = WorkflowService.generate_onboarding_brief(
                workspace_id=workspace_id,
                role=role_val,
                cutoff_date=p.get("cutoff_date"),
            )
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED" if rep["evidence_ids"] else "PARTIAL",
                "summary": f"Onboarding Brief for '{role_val}' generated & saved:\n\n{rep['content_markdown'][:1200]}",
                "evidence_ids": rep["evidence_ids"][:8],
                "missing_information": [],
                "data": rep,
            }

        if action_id == "generate_report":
            rt = p.get("report_type") or "project_handover"
            rep = ReportService.generate_report(
                workspace_id=workspace_id,
                report_type=rt,
                start_date=p.get("start_date"),
                end_date=p.get("end_date"),
                cutoff_date=p.get("cutoff_date"),
            )
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED" if rep["evidence_ids"] else "PARTIAL",
                "summary": f"Report generated & saved ({rep['title']}, v{rep['version']}):\n\n{rep['content_markdown'][:1200]}",
                "evidence_ids": rep["evidence_ids"][:8],
                "missing_information": [rep["missing_evidence_note"]] if rep.get("missing_evidence_note") else [],
                "data": rep,
            }

        if action_id == "find_risks":
            sig_res = SignalService.list_signals(workspace_id, auto_recompute=True)
            risks = [s for s in sig_res["items"] if s["signal_type"] in RISK_SIGNAL_TYPES]
            ev_ids = list(dict.fromkeys(eid for s in risks for eid in s["evidence_ids"]))[:8]
            if not risks:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "NOT_FOUND",
                    "summary": "No active risk signals were detected in the reviewed project sources.",
                    "evidence_ids": [],
                    "missing_information": [],
                    "data": {"items": []},
                }
            lines = [f"- [{r['severity'].upper()}] {r['title']}: {r['explanation'][:140]}" for r in risks[:6]]
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED" if ev_ids else "PARTIAL",
                "summary": f"Detected {len(risks)} active project risk(s):\n" + "\n".join(lines),
                "evidence_ids": ev_ids,
                "missing_information": [],
                "data": {"items": risks},
            }

        if action_id == "find_knowledge_gaps":
            sig_res = SignalService.list_signals(workspace_id, auto_recompute=True)
            gaps = [s for s in sig_res["items"] if s["signal_type"] in GAP_SIGNAL_TYPES]
            ev_ids = list(dict.fromkeys(eid for s in gaps for eid in s["evidence_ids"]))[:8]
            if not gaps:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "NOT_FOUND",
                    "summary": "No knowledge gaps (missing owners/dates, unanswered questions, or undocumented references) detected in the reviewed workspace sources.",
                    "evidence_ids": [],
                    "missing_information": [],
                    "data": {"items": []},
                }
            lines = [f"- [{g['signal_type']}] {g['title']} — {g['scope_reviewed']}" for g in gaps[:6]]
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED" if ev_ids else "PARTIAL",
                "summary": f"Detected {len(gaps)} knowledge gap(s):\n" + "\n".join(lines),
                "evidence_ids": ev_ids,
                "missing_information": [],
                "data": {"items": gaps},
            }

        if action_id == "compare_documents":
            with get_db() as conn:
                srcs = [
                    dict(r) for r in conn.execute(
                        "SELECT id, filename, file_type, version FROM sources WHERE workspace_id = ? AND file_type != 'whatsapp' ORDER BY updated_at DESC",
                        (workspace_id,),
                    ).fetchall()
                ]
            if not srcs:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "NOT_FOUND",
                    "summary": "No non-chat documents uploaded yet to compare.",
                    "evidence_ids": [],
                    "missing_information": ["Upload at least two documents or two versions of a document to compare."],
                    "data": None,
                }
            src_a_id = p.get("source_a_id") or srcs[0]["id"]
            src_b_id = p.get("source_b_id") or (srcs[1]["id"] if len(srcs) >= 2 else None)
            if not src_b_id and srcs[0]["version"] < 2:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "PARTIAL",
                    "summary": f"Only one document version ('{srcs[0]['filename']}' v1) exists. Upload a second document or new version to compare changes.",
                    "evidence_ids": [],
                    "missing_information": ["Need >=2 documents or >=2 versions for comparison."],
                    "data": None,
                }
            cmp_res = DocumentCompareService.compare_versions(
                workspace_id=workspace_id,
                source_a_id=src_a_id,
                source_b_id=src_b_id,
            )
            sm = cmp_res["summary"]
            summary = (
                f"Comparison of {cmp_res['source_a']['filename']} (v{cmp_res['source_a']['version_number']}) vs "
                f"{cmp_res['source_b']['filename']} (v{cmp_res['source_b']['version_number']}): "
                f"{sm['added_count']} added, {sm['removed_count']} removed, {sm['changed_count']} changed "
                f"({sm['semantic_inferred_change_count']} inferred semantic shift(s))."
            )
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED",
                "summary": summary,
                "evidence_ids": [],
                "missing_information": [],
                "data": cmp_res,
            }

        if action_id == "show_dependencies":
            dep = ExecutionService.get_dependencies_overview(workspace_id)
            ev_ids = list(dict.fromkeys(e["evidence_id"] for e in dep["edges"] if e.get("evidence_id")))[:8]
            if not dep["edges"]:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "NOT_FOUND",
                    "summary": dep["empty_state_note"] or "No dependency edges recorded yet.",
                    "evidence_ids": [],
                    "missing_information": [],
                    "data": dep,
                }
            lines = [f"- {e['from_task_title']} ({e['dependency_type']}) -> {e['to_task_title']}" for e in dep["edges"][:8]]
            if dep["has_cycles"]:
                lines.append(f"Cycle warning: {dep['cycles'][0]['message']}")
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED",
                "summary": f"Recorded {len(dep['edges'])} dependency edge(s):\n" + "\n".join(lines),
                "evidence_ids": ev_ids,
                "missing_information": [],
                "data": dep,
            }

        if action_id == "show_timeline":
            start_d = p.get("start_date")
            end_d = p.get("end_date")
            clauses = [
                "m.workspace_id = ?",
                "m.is_deleted = 0",
                "(s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)",
            ]
            sql_p: list[Any] = [workspace_id]
            if start_d:
                clauses.append("m.occurred_at >= ?")
                sql_p.append(start_d)
            if end_d:
                sql_p.append(f"{end_d}T23:59:59" if len(end_d) == 10 else end_d)
                clauses.append("m.occurred_at <= ?")
            with get_db() as conn:
                rows = [
                    dict(r) for r in conn.execute(
                        f"""
                        SELECT m.id, m.source_id, m.sender, m.content, m.raw_timestamp, m.occurred_at, er.id AS evidence_id
                        FROM messages m
                        JOIN sources s ON s.id = m.source_id
                        LEFT JOIN evidence_references er ON er.message_id = m.id AND er.workspace_id = m.workspace_id
                        WHERE {' AND '.join(clauses)}
                        ORDER BY m.occurred_at ASC, m.line_start ASC
                        LIMIT 15
                        """,
                        sql_p,
                    ).fetchall()
                ]
            if not rows:
                return {
                    "action_id": action_id,
                    "label": defn["label"],
                    "target_tab": defn["target_tab"],
                    "result_status": "NOT_FOUND",
                    "summary": "No timeline events recorded in the selected workspace/range.",
                    "evidence_ids": [],
                    "missing_information": [],
                    "data": {"items": []},
                }
            ev_ids = []
            lines = []
            for r in rows[:8]:
                eid = r["evidence_id"] or ExecutionService._ensure_evidence(workspace_id, r["source_id"], "message", r["id"], r["content"])
                ev_ids.append(eid)
                lines.append(f"- [{r['raw_timestamp'] or r['occurred_at'][:10]}] {r['sender'] or 'System'}: {r['content'][:100]}")
            return {
                "action_id": action_id,
                "label": defn["label"],
                "target_tab": defn["target_tab"],
                "result_status": "SUPPORTED",
                "summary": f"Timeline highlights ({len(rows)} shown):\n" + "\n".join(lines),
                "evidence_ids": list(dict.fromkeys(ev_ids))[:8],
                "missing_information": [],
                "data": {"items": rows},
            }

        raise ValueError(f"Action '{action_id}' handler missing.")


class FeatureRegistry:
    """Admin/developer feature readiness & live dependency diagnostics (never claims active if route missing)."""

    FEATURES = [
        ("workspace_management", "Workspace & Settings CRUD", "/api/workspaces"),
        ("multimodal_ingestion", "WhatsApp & Document Ingestion + Versions", "/api/workspaces/{workspace_id}/sources/upload"),
        ("universal_assistant", "Universal Grounded Assistant & Abstention", "/api/workspaces/{workspace_id}/ask"),
        ("central_action_registry", "Central Action & Quick-Command Router", "/api/workspaces/{workspace_id}/actions/execute"),
        ("task_decision_intel", "Task & Decision History Engine", "/api/workspaces/{workspace_id}/tasks"),
        ("timeline_time_travel", "Temporal Explorer, Diff & Threads", "/api/workspaces/{workspace_id}/temporal/as-of"),
        ("knowledge_graph", "Knowledge Graph & Technical Architecture", "/api/workspaces/{workspace_id}/graph"),
        ("dependencies_milestones", "Dependencies, Milestones & Team Responsibility", "/api/workspaces/{workspace_id}/dependencies"),
        ("proactive_signals", "Proactive Risks, Knowledge Gaps & Pulse", "/api/workspaces/{workspace_id}/signals"),
        ("workflows_assistant", "Smart Replies, Meeting Agenda & Onboarding", "/api/workspaces/{workspace_id}/reply-drafts"),
        ("briefings_exports", "Briefings, Handover Reports & MD/PDF/CSV Exports", "/api/workspaces/{workspace_id}/reports/generate"),
    ]

    @classmethod
    def get_diagnostics(cls, request: Request | None = None) -> dict[str, Any]:
        if request is not None:
            route_paths = {getattr(r, "path", "") for r in request.app.routes}
        else:
            from src.backend.main import app as fastapi_app
            route_paths = {getattr(r, "path", "") for r in fastapi_app.routes}
        now = datetime.now(timezone.utc).isoformat()

        from src.backend.security import redact_secrets
        from src.backend.telemetry import telemetry, workspace_cache

        db_ok = True
        migration_count = 0
        index_status: dict[str, int] = {
            "workspaces": 0,
            "active_messages": 0,
            "active_blocks": 0,
            "embeddings": 0,
            "fts_messages": 0,
            "fts_blocks": 0,
        }
        latest_failed_jobs: list[dict[str, Any]] = []
        try:
            with get_db() as conn:
                migration_count = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
                index_status["workspaces"] = conn.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0]
                index_status["active_messages"] = conn.execute("SELECT COUNT(*) FROM messages WHERE is_deleted = 0").fetchone()[0]
                index_status["active_blocks"] = conn.execute("SELECT COUNT(*) FROM document_blocks").fetchone()[0]
                index_status["embeddings"] = conn.execute("SELECT COUNT(*) FROM message_embeddings").fetchone()[0]
                index_status["fts_messages"] = conn.execute("SELECT COUNT(*) FROM fts_messages").fetchone()[0]
                index_status["fts_blocks"] = conn.execute("SELECT COUNT(*) FROM fts_document_blocks").fetchone()[0]

                for r in conn.execute(
                    """
                    SELECT id, workspace_id, source_id, status, error_code, error_message, finished_at
                    FROM ingestion_jobs
                    WHERE status = 'failed'
                    ORDER BY finished_at DESC
                    LIMIT 5
                    """
                ).fetchall():
                    latest_failed_jobs.append({
                        "job_type": "ingestion",
                        "job_id": r["id"],
                        "workspace_id": r["workspace_id"],
                        "source_id": r["source_id"],
                        "error_code": r["error_code"] or "INGESTION_FAILED",
                        "error_message": redact_secrets(r["error_message"] or "")[:180],
                        "finished_at": r["finished_at"],
                    })
                for r in conn.execute(
                    """
                    SELECT id, workspace_id, report_type, status, error_message, finished_at
                    FROM report_jobs
                    WHERE status = 'failed'
                    ORDER BY finished_at DESC
                    LIMIT 5
                    """
                ).fetchall():
                    latest_failed_jobs.append({
                        "job_type": "report",
                        "job_id": r["id"],
                        "workspace_id": r["workspace_id"],
                        "report_type": r["report_type"],
                        "error_code": "REPORT_FAILED",
                        "error_message": redact_secrets(r["error_message"] or "")[:180],
                        "finished_at": r["finished_at"],
                    })
        except Exception:
            db_ok = False

        features_out = []
        for f_id, name, req_route in cls.FEATURES:
            route_present = req_route in route_paths
            status = "active" if (route_present and db_ok) else "unavailable"
            features_out.append({
                "id": f_id,
                "name": name,
                "required_route": req_route,
                "route_registered": route_present,
                "status": status,
            })

        def _mod_ok(mod_name: str) -> bool:
            try:
                importlib.import_module(mod_name)
                return True
            except ImportError:
                return False

        providers = {
            "database_sqlite": {"status": "healthy" if db_ok else "error", "migrations_applied": migration_count},
            "pdf_parser_exporter": {"status": "available" if _mod_ok("pypdf") else "unavailable"},
            "docx_parser": {"status": "available" if _mod_ok("docx") else "unavailable"},
            "pptx_parser": {"status": "available" if _mod_ok("pptx") else "unavailable"},
            "xlsx_parser": {"status": "available" if _mod_ok("openpyxl") else "unavailable"},
            "embeddings": {"provider": settings.EMBEDDING_PROVIDER, "model": settings.EMBEDDING_MODEL, "status": "available"},
            "llm_generation": {
                "status": "configured" if (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY) else "unavailable (deterministic grounded mode active)",
                "gemini_configured": bool(settings.GEMINI_API_KEY),
                "openai_configured": bool(settings.OPENAI_API_KEY),
            },
            "ocr_vision": {"status": "unavailable (files stored cleanly as un-interpreted)" if not settings.GEMINI_API_KEY else "configured"},
            "speech_to_text": {"status": "unavailable (no STT provider key configured)"},
        }

        return {
            "checked_at": now,
            "overall_status": "healthy" if db_ok and all(f["status"] == "active" for f in features_out) else "degraded",
            "features": features_out,
            "providers": providers,
            "index_status": index_status,
            "cache": workspace_cache.stats(),
            "telemetry": telemetry.snapshot(),
            "security": {
                "deployment_mode": "token_protected" if settings.APP_AUTH_TOKEN else "local_single_user",
                "auth_token_configured": bool(settings.APP_AUTH_TOKEN),
                "rate_limit_enabled": settings.RATE_LIMIT_ENABLED,
                "rate_limit_rpm": settings.RATE_LIMIT_RPM,
                "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
                "max_zip_uncompressed_mb": settings.MAX_ZIP_UNCOMPRESSED_MB,
                "max_pdf_pages": settings.MAX_PDF_PAGES,
                "workspace_isolation_note": "Workspaces enforce strict logical data isolation on every DB/storage path; local workspace IDs are not multi-user auth unless APP_AUTH_TOKEN is enabled.",
            },
            "latest_failed_jobs": latest_failed_jobs[:10],
            "registered_actions_count": len(ACTION_DEFINITIONS),
        }
