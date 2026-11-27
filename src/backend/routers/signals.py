from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from src.backend.services.signal_service import SignalService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Proactive Signals & Pulse"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class SignalStatusRequest(BaseModel):
    action: str  # acknowledge | dismiss | snooze | resolve | reopen
    note: str = ""
    snoozed_until: str | None = None
    actor: str = "user"


@router.get("/signals")
def list_signals(
    workspace_id: str,
    status: str | None = Query(None),
    severity: str | None = Query(None),
    signal_type: str | None = Query(None),
    include_resolved: bool = Query(False),
    include_dismissed: bool = Query(False),
    as_of_date: str | None = Query(None),
):
    _require_workspace(workspace_id)
    return SignalService.list_signals(
        workspace_id=workspace_id,
        status=status,
        severity=severity,
        signal_type=signal_type,
        include_resolved=include_resolved,
        include_dismissed=include_dismissed,
        as_of_date=as_of_date,
    )


@router.post("/signals/recompute")
def recompute_signals(workspace_id: str, as_of_date: str | None = Query(None)):
    _require_workspace(workspace_id)
    return SignalService.recompute_signals(workspace_id=workspace_id, as_of_date=as_of_date)


@router.get("/signals/{signal_id}")
def get_signal_detail(workspace_id: str, signal_id: str):
    _require_workspace(workspace_id)
    try:
        return SignalService.get_signal_detail(workspace_id=workspace_id, signal_id=signal_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/signals/{signal_id}/status")
def update_signal_status(workspace_id: str, signal_id: str, payload: SignalStatusRequest):
    _require_workspace(workspace_id)
    try:
        return SignalService.update_signal_status(
            workspace_id=workspace_id,
            signal_id=signal_id,
            action=payload.action,
            note=payload.note,
            snoozed_until=payload.snoozed_until,
            actor=payload.actor,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/pulse")
def get_project_pulse(
    workspace_id: str,
    days: int = Query(7, ge=1, le=365),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    as_of_date: str | None = Query(None),
):
    _require_workspace(workspace_id)
    return SignalService.get_project_pulse(
        workspace_id=workspace_id,
        days=days,
        start_date=start_date,
        end_date=end_date,
        as_of_date=as_of_date,
    )
