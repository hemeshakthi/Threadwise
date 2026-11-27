from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.backend.parsers.multilingual import translate_text_optional
from src.backend.services.temporal_service import TemporalService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Temporal & Multilingual"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class ThreadCorrectionPayload(BaseModel):
    action: str = Field(..., pattern="^(ignore|confirm|unlink_message)$")
    message_id: str | None = None
    reason: str = ""
    actor: str = "user"


class TranslatePayload(BaseModel):
    text: str = Field(..., min_length=1, max_length=8000)
    target_lang: str = Field(default="en", pattern="^(en|hinglish|hi)$")


@router.get("/temporal/as-of")
def get_state_as_of(workspace_id: str, at: str = Query(...)):
    _require_workspace(workspace_id)
    try:
        return TemporalService.reconstruct_state_as_of(workspace_id, at)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/temporal/compare")
def compare_dates(workspace_id: str, date_a: str = Query(...), date_b: str = Query(...)):
    _require_workspace(workspace_id)
    try:
        return TemporalService.compare_dates(workspace_id, date_a, date_b)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/temporal/reactions")
def list_reactions(workspace_id: str):
    _require_workspace(workspace_id)
    return TemporalService.get_reactions_summary(workspace_id)


@router.get("/threads")
def list_discussion_threads(
    workspace_id: str,
    include_ignored: bool = Query(False),
    message_id: str | None = Query(None),
):
    _require_workspace(workspace_id)
    threads = TemporalService.reconstruct_threads(workspace_id, force=False)
    if include_ignored:
        threads = TemporalService.list_threads(workspace_id, include_ignored=True)
    if message_id:
        threads = [t for t in threads if any(m["message_id"] == message_id for m in t["messages"])]
    return {"total": len(threads), "items": threads}


@router.post("/threads/reconstruct")
def rebuild_discussion_threads(workspace_id: str):
    _require_workspace(workspace_id)
    threads = TemporalService.reconstruct_threads(workspace_id, force=True)
    return {"total": len(threads), "items": threads}


@router.post("/threads/{thread_id}/correct")
def correct_discussion_thread(workspace_id: str, thread_id: str, payload: ThreadCorrectionPayload):
    _require_workspace(workspace_id)
    try:
        return TemporalService.correct_thread(
            workspace_id=workspace_id,
            thread_id=thread_id,
            action=payload.action,
            message_id=payload.message_id,
            reason=payload.reason,
            actor=payload.actor,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/translate")
def translate_content(workspace_id: str, payload: TranslatePayload):
    _require_workspace(workspace_id)
    return translate_text_optional(payload.text, target_lang=payload.target_lang)
