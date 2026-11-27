from fastapi import APIRouter, HTTPException, Query
from src.backend.database import get_db
from src.backend.models.canonical import (
    AuditEventResponse,
    DecisionCorrectionRequest,
    DecisionProjectionResponse,
    ExtractionRequest,
    ExtractionRunDetail,
    OwnerSummaryResponse,
    TaskCorrectionRequest,
    TaskProjectionResponse,
    UnresolvedItemsResponse,
)
from src.backend.repositories.canonical_repo import CanonicalRepository
from src.backend.repositories.evidence_repo import EvidenceRepository
from src.backend.services.execution_service import ExecutionService
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.signal_service import SignalService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Task & Decision Intelligence"])

def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.post("/extract", response_model=ExtractionRunDetail)
def trigger_extraction(workspace_id: str, payload: ExtractionRequest | None = None):
    _require_workspace(workspace_id)
    req = payload or ExtractionRequest()
    try:
        res = ExtractionService.run_incremental(
            workspace_id=workspace_id,
            source_id=req.source_id,
            reconcile=req.reconcile,
        )
        SignalService.recompute_signals(workspace_id)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("/extraction-runs", response_model=list[ExtractionRunDetail])
def list_extraction_runs(workspace_id: str):
    _require_workspace(workspace_id)
    return ExtractionService.list_extraction_runs(workspace_id)

@router.get("/tasks", response_model=list[TaskProjectionResponse])
def list_tasks(
    workspace_id: str,
    status: str | None = Query(None),
    owner: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    _require_workspace(workspace_id)
    items = CanonicalRepository.list_tasks(workspace_id, status=status, owner=owner)
    if search:
        q = search.lower()
        items = [t for t in items if q in t.title.lower() or (t.current_owner_name and q in t.current_owner_name.lower())]
    return items[offset: offset + limit]

@router.get("/tasks/{task_id}/history")
def get_task_history(workspace_id: str, task_id: str):
    _require_workspace(workspace_id)
    proj = CanonicalRepository.get_task(workspace_id, task_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Task not found in this workspace")
    events = CanonicalRepository.get_task_history(workspace_id, task_id)
    enriched = []
    for ev in events:
        cit = EvidenceRepository.resolve_citation(workspace_id, ev.evidence_id)
        enriched.append({"event": ev.model_dump(), "citation": cit.model_dump() if cit else None})
    return {"task": proj.model_dump(), "history": enriched}

@router.post("/tasks/{task_id}/correct", response_model=TaskProjectionResponse)
def correct_task(workspace_id: str, task_id: str, payload: TaskCorrectionRequest):
    _require_workspace(workspace_id)
    try:
        updated = CanonicalRepository.correct_task(workspace_id, task_id, payload)
        SignalService.recompute_signals(workspace_id)
        return updated
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("/owners", response_model=list[OwnerSummaryResponse])
def list_owners(workspace_id: str):
    _require_workspace(workspace_id)
    return ExtractionService.get_owner_summaries(workspace_id)

@router.get("/decisions", response_model=list[DecisionProjectionResponse])
def list_decisions(
    workspace_id: str,
    status: str | None = Query(None),
    topic: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    _require_workspace(workspace_id)
    items = CanonicalRepository.list_decisions(workspace_id, status=status)
    if topic:
        items = [d for d in items if d.normalized_topic == topic.lower()]
    if search:
        q = search.lower()
        items = [d for d in items if q in d.current_decision_text.lower() or q in d.topic.lower()]
    return items[offset: offset + limit]

@router.get("/decisions/{decision_id}/history")
def get_decision_history(workspace_id: str, decision_id: str):
    _require_workspace(workspace_id)
    proj = CanonicalRepository.get_decision(workspace_id, decision_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Decision not found in this workspace")
    events = CanonicalRepository.get_decision_history(workspace_id, decision_id)
    enriched = []
    for ev in events:
        cit = EvidenceRepository.resolve_citation(workspace_id, ev.evidence_id)
        enriched.append({"event": ev.model_dump(), "citation": cit.model_dump() if cit else None})
    return {"decision": proj.model_dump(), "history": enriched}

@router.post("/decisions/{decision_id}/correct", response_model=DecisionProjectionResponse)
def correct_decision(workspace_id: str, decision_id: str, payload: DecisionCorrectionRequest):
    _require_workspace(workspace_id)
    try:
        updated = CanonicalRepository.correct_decision(workspace_id, decision_id, payload)
        SignalService.recompute_signals(workspace_id)
        return updated
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("/unresolved", response_model=UnresolvedItemsResponse)
def get_unresolved_items(workspace_id: str):
    _require_workspace(workspace_id)
    return ExtractionService.get_unresolved_items(workspace_id)

@router.get("/audit-events", response_model=list[AuditEventResponse])
def list_audit_events(workspace_id: str):
    _require_workspace(workspace_id)
    return CanonicalRepository.list_audit_events(workspace_id)

@router.get("/milestones")
def list_milestones(
    workspace_id: str,
    as_of_date: str | None = Query(None),
    status: str | None = Query(None),
):
    _require_workspace(workspace_id)
    return ExecutionService.list_milestones(workspace_id, as_of_date=as_of_date, status=status)

@router.get("/timeline")
def get_timeline(
    workspace_id: str,
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    sender: str | None = Query(None),
    source_id: str | None = Query(None),
    topic: str | None = Query(None),
    event_type: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    _require_workspace(workspace_id)
    clauses = [
        "m.workspace_id = ?",
        "m.is_deleted = 0",
        "(s.current_version_id IS NULL OR m.source_version_id = s.current_version_id)"
    ]
    params: list = [workspace_id]
    if start_date:
        clauses.append("m.occurred_at >= ?")
        params.append(start_date)
    if end_date:
        end_bound = f"{end_date}T23:59:59" if len(end_date) == 10 else end_date
        clauses.append("m.occurred_at <= ?")
        params.append(end_bound)
    if sender:
        clauses.append("m.sender = ?")
        params.append(sender)
    if source_id:
        clauses.append("m.source_id = ?")
        params.append(source_id)
    if event_type and event_type != "all":
        clauses.append("m.message_type = ?")
        params.append(event_type)
    if topic:
        clauses.append("(m.content LIKE ? OR m.normalized_content LIKE ?)")
        params.extend([f"%{topic}%", f"%{topic.lower()}%"])
    if search:
        clauses.append("(m.content LIKE ? OR m.normalized_content LIKE ?)")
        params.extend([f"%{search}%", f"%{search.lower()}%"])

    where_sql = " AND ".join(clauses)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"SELECT COUNT(*) FROM messages m JOIN sources s ON s.id = m.source_id WHERE {where_sql}",
            params
        )
        total = cursor.fetchone()[0]

        cursor.execute(
            f"""
            SELECT m.id, m.source_id, s.filename AS source_filename, m.line_start, m.line_end,
                   m.raw_timestamp, m.occurred_at, m.sender, m.content, m.language,
                   m.message_type, m.reply_to, m.is_system, m.is_media, m.is_edited, m.metadata_json
            FROM messages m
            JOIN sources s ON s.id = m.source_id
            WHERE {where_sql}
            ORDER BY m.occurred_at ASC, m.line_start ASC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset]
        )
        items = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            "SELECT DISTINCT sender FROM messages WHERE workspace_id = ? AND sender IS NOT NULL ORDER BY sender ASC",
            (workspace_id,)
        )
        participants = [r["sender"] for r in cursor.fetchall()]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "participants": participants,
        "items": items
    }

@router.get("/overview")
def get_workspace_overview(workspace_id: str):
    _require_workspace(workspace_id)
    tasks = CanonicalRepository.list_tasks(workspace_id)
    decisions = CanonicalRepository.list_decisions(workspace_id)
    owners = ExtractionService.get_owner_summaries(workspace_id)
    unresolved = ExtractionService.get_unresolved_items(workspace_id)
    sources = IngestionService.list_sources(workspace_id)
    milestones = ExecutionService.list_milestones(workspace_id)

    confirmed_decisions = [d.model_dump() for d in decisions if d.current_status == "confirmed"]
    superseded_decisions = [d.model_dump() for d in decisions if d.current_status == "superseded"]

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT 'task' AS kind, title AS label, owner_name AS actor, status_value AS status,
                   occurred_at, evidence_id
            FROM task_events
            WHERE workspace_id = ?
            UNION ALL
            SELECT 'decision' AS kind, topic AS label, proposed_by AS actor, status_value AS status,
                   occurred_at, evidence_id
            FROM decision_events
            WHERE workspace_id = ?
            ORDER BY occurred_at DESC
            LIMIT 12
            """,
            (workspace_id, workspace_id)
        )
        recent_events = [dict(r) for r in cursor.fetchall()]

    for ev in recent_events:
        cit = EvidenceRepository.resolve_citation(workspace_id, ev["evidence_id"])
        ev["citation"] = cit.model_dump() if cit else None

    counts = {
        "total_tasks": len(tasks),
        "confirmed_completed": sum(1 for t in tasks if t.current_status == "completed"),
        "completion_unconfirmed": sum(1 for t in tasks if t.current_status == "completion_unconfirmed"),
        "in_progress": sum(1 for t in tasks if t.current_status in ["in_progress", "assigned"]),
        "blocked": sum(1 for t in tasks if t.current_status == "blocked"),
        "unassigned": len(unresolved["unassigned_tasks"]),
        "conflicting": len(unresolved["conflicting_tasks"]),
        "confirmed_decisions": len(confirmed_decisions),
        "superseded_decisions": len(superseded_decisions),
    }

    return {
        "workspace_id": workspace_id,
        "counts": counts,
        "confirmed_decisions": confirmed_decisions,
        "superseded_decisions": superseded_decisions,
        "tasks": [t.model_dump() for t in tasks],
        "owners": owners,
        "unresolved": unresolved,
        "milestones": milestones,
        "recent_events": recent_events,
        "sources": [s.model_dump() for s in sources],
    }
