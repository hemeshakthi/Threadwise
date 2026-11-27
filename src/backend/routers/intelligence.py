from fastapi import APIRouter, HTTPException, Query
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
from src.backend.services.extraction_service import ExtractionService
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
        return ExtractionService.run_incremental(
            workspace_id=workspace_id,
            source_id=req.source_id,
            reconcile=req.reconcile,
        )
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
    owner: str | None = Query(None)
):
    _require_workspace(workspace_id)
    return CanonicalRepository.list_tasks(workspace_id, status=status, owner=owner)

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
        return CanonicalRepository.correct_task(workspace_id, task_id, payload)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("/owners", response_model=list[OwnerSummaryResponse])
def list_owners(workspace_id: str):
    _require_workspace(workspace_id)
    return ExtractionService.get_owner_summaries(workspace_id)

@router.get("/decisions", response_model=list[DecisionProjectionResponse])
def list_decisions(workspace_id: str, status: str | None = Query(None)):
    _require_workspace(workspace_id)
    return CanonicalRepository.list_decisions(workspace_id, status=status)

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
        return CanonicalRepository.correct_decision(workspace_id, decision_id, payload)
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
