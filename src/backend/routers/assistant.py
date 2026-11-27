from fastapi import APIRouter, HTTPException, status
from src.backend.models.assistant import (
    AskRequest,
    AskResponse,
    FeedbackRequest,
    FeedbackResponse,
    SessionCreateRequest,
    SessionDetailResponse,
    SessionSummary,
)
from src.backend.services.assistant_service import AssistantOrchestrator
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["AI Assistant"])

def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.post("/ask", response_model=AskResponse)
def ask_assistant(workspace_id: str, payload: AskRequest):
    _require_workspace(workspace_id)
    try:
        return AssistantOrchestrator.ask(workspace_id, payload)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(workspace_id: str):
    _require_workspace(workspace_id)
    return AssistantOrchestrator.list_sessions(workspace_id)

@router.post("/sessions", response_model=SessionSummary, status_code=status.HTTP_201_CREATED)
def create_session(workspace_id: str, payload: SessionCreateRequest | None = None):
    _require_workspace(workspace_id)
    title = payload.title if payload else None
    return AssistantOrchestrator.create_session(workspace_id, title=title)

@router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
def get_session(workspace_id: str, session_id: str):
    _require_workspace(workspace_id)
    detail = AssistantOrchestrator.get_session_detail(workspace_id, session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail

@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(workspace_id: str, session_id: str):
    _require_workspace(workspace_id)
    deleted = AssistantOrchestrator.delete_session(workspace_id, session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")

@router.post("/answers/{answer_id}/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
def submit_answer_feedback(workspace_id: str, answer_id: str, payload: FeedbackRequest):
    _require_workspace(workspace_id)
    try:
        return AssistantOrchestrator.submit_feedback(workspace_id, answer_id, payload)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
