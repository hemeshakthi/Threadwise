from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.backend.services.execution_service import ExecutionService
from src.backend.services.signal_service import SignalService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Execution Intelligence"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class AddDependencyRequest(BaseModel):
    from_task_id: str
    to_task_id: str
    dependency_type: str = "blocks"
    evidence_id: str
    rationale: str = ""
    actor: str = "user"


class ReviewDependencyRequest(BaseModel):
    action: str  # confirm | correct | remove | restore
    dependency_type: str | None = None
    swap_direction: bool = False
    rationale: str | None = None
    reason: str = ""
    actor: str = "user"


class MilestoneCorrectionRequest(BaseModel):
    status_value: str
    target_date_iso: str | None = None
    actual_date_iso: str | None = None
    expected_deliverables: str | None = None
    reason: str = ""
    evidence_id: str | None = None
    actor: str = "user"


@router.get("/dependencies")
def get_dependencies(
    workspace_id: str,
    task_id: str | None = Query(None),
    dependency_type: str | None = Query(None),
    include_inferred: bool = Query(True),
    include_removed: bool = Query(False),
    module: str | None = Query(None),
):
    _require_workspace(workspace_id)
    return ExecutionService.get_dependencies_overview(
        workspace_id=workspace_id,
        task_id=task_id,
        dependency_type=dependency_type,
        include_inferred=include_inferred,
        include_removed=include_removed,
        module=module,
    )


@router.post("/dependencies/extract")
def extract_dependencies_and_milestones(workspace_id: str):
    _require_workspace(workspace_id)
    stats = ExecutionService.sync_execution_intelligence(workspace_id, force=True)
    overview = ExecutionService.get_dependencies_overview(workspace_id, auto_sync=False)
    return {**overview, "extraction_stats": stats}


@router.post("/dependencies")
def add_dependency(workspace_id: str, payload: AddDependencyRequest):
    _require_workspace(workspace_id)
    try:
        res = ExecutionService.add_manual_dependency(
            workspace_id=workspace_id,
            from_task_id=payload.from_task_id,
            to_task_id=payload.to_task_id,
            dependency_type=payload.dependency_type,
            evidence_id=payload.evidence_id,
            rationale=payload.rationale,
            actor=payload.actor,
        )
        SignalService.recompute_signals(workspace_id)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/dependencies/{edge_id}/review")
def review_dependency(workspace_id: str, edge_id: str, payload: ReviewDependencyRequest):
    _require_workspace(workspace_id)
    try:
        res = ExecutionService.review_dependency(
            workspace_id=workspace_id,
            edge_id=edge_id,
            action=payload.action,
            dependency_type=payload.dependency_type,
            swap_direction=payload.swap_direction,
            rationale=payload.rationale,
            reason=payload.reason,
            actor=payload.actor,
        )
        SignalService.recompute_signals(workspace_id)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/milestones/{milestone_id}/correct")
def correct_milestone(workspace_id: str, milestone_id: str, payload: MilestoneCorrectionRequest):
    _require_workspace(workspace_id)
    try:
        res = ExecutionService.correct_milestone(
            workspace_id=workspace_id,
            milestone_id=milestone_id,
            status_value=payload.status_value,
            target_date_iso=payload.target_date_iso,
            actual_date_iso=payload.actual_date_iso,
            expected_deliverables=payload.expected_deliverables,
            reason=payload.reason,
            evidence_id=payload.evidence_id,
            actor=payload.actor,
        )
        SignalService.recompute_signals(workspace_id)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/workload")
def get_workload(
    workspace_id: str,
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    owner: str | None = Query(None),
    status: str | None = Query(None),
    module: str | None = Query(None),
):
    _require_workspace(workspace_id)
    return ExecutionService.get_workload_analysis(
        workspace_id=workspace_id,
        start_date=start_date,
        end_date=end_date,
        owner=owner,
        status=status,
        module=module,
    )
