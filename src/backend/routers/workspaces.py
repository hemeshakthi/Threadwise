from fastapi import APIRouter, HTTPException, status
from src.backend.models.workspace import (
    WorkspaceCreate,
    WorkspaceUpdate,
    WorkspaceResponse,
    WorkspaceSettings,
    WorkspaceSettingsUpdate,
)
from src.backend.services.signal_service import SignalService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])

@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces():
    return WorkspaceService.list_workspaces()

@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(payload: WorkspaceCreate):
    return WorkspaceService.create_workspace(payload)

@router.get("/{workspace_id}", response_model=WorkspaceResponse)
def get_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(workspace_id: str, payload: WorkspaceUpdate):
    ws = WorkspaceService.update_workspace(workspace_id, payload)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(workspace_id: str):
    deleted = WorkspaceService.delete_workspace(workspace_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Workspace not found")

@router.get("/{workspace_id}/settings", response_model=WorkspaceSettings)
def get_workspace_settings(workspace_id: str):
    settings_obj = WorkspaceService.get_settings(workspace_id)
    if not settings_obj:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return settings_obj

@router.patch("/{workspace_id}/settings", response_model=WorkspaceSettings)
def update_workspace_settings(workspace_id: str, payload: WorkspaceSettingsUpdate):
    settings_obj = WorkspaceService.update_settings(workspace_id, payload)
    if not settings_obj:
        raise HTTPException(status_code=404, detail="Workspace not found")
    SignalService.recompute_signals(workspace_id)
    return settings_obj
