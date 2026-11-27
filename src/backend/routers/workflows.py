from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from src.backend.services.workflow_service import ProviderUnavailableError, WorkflowService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Smart Replies, Agenda & Onboarding"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class ReplyDraftCreateRequest(BaseModel):
    target_type: str = Field(default="custom", pattern="^(message|thread|answer|custom)$")
    target_id: str | None = None
    target_text: str | None = None
    intent: str = "clarify"
    tone: str = "concise_professional"
    length_pref: str = Field(default="medium", pattern="^(short|medium|detailed)$")
    language: str = Field(default="en", pattern="^(auto|en|hinglish)$")
    parent_draft_id: str | None = None
    require_llm: bool = False


class ReplyDraftUpdateRequest(BaseModel):
    edited_text: str = Field(..., min_length=1)


class ReplyDraftTransformRequest(BaseModel):
    action: str = Field(..., pattern="^(shorten|clearer|change_tone|regenerate)$")
    tone: str | None = None


class MeetingAgendaRequest(BaseModel):
    title: str | None = None
    meeting_datetime: str | None = None
    topics: list[str] = Field(default_factory=list)
    participants: list[str] = Field(default_factory=list)
    start_date: str | None = None
    end_date: str | None = None
    parent_report_id: str | None = None
    require_llm: bool = False


class OnboardingBriefRequest(BaseModel):
    role: str = "General Contributor"
    cutoff_date: str | None = None
    parent_report_id: str | None = None
    require_llm: bool = False


class ReportUpdateRequest(BaseModel):
    edited_markdown: str = Field(..., min_length=1)
    title: str | None = None


@router.get("/workflow-runs")
def list_workflow_runs(workspace_id: str, workflow_type: str | None = Query(None)):
    _require_workspace(workspace_id)
    return WorkflowService.list_workflow_runs(workspace_id, workflow_type=workflow_type)


@router.post("/reply-drafts")
def create_reply_draft(workspace_id: str, payload: ReplyDraftCreateRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.generate_reply_draft(
            workspace_id=workspace_id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            target_text=payload.target_text,
            intent=payload.intent,
            tone=payload.tone,
            length_pref=payload.length_pref,
            language="en" if payload.language == "auto" else payload.language,
            parent_draft_id=payload.parent_draft_id,
            require_llm=payload.require_llm,
        )
    except ProviderUnavailableError as pe:
        raise HTTPException(status_code=503, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/reply-drafts")
def list_reply_drafts(workspace_id: str):
    _require_workspace(workspace_id)
    return WorkflowService.list_reply_drafts(workspace_id)


@router.get("/reply-drafts/{draft_id}")
def get_reply_draft(workspace_id: str, draft_id: str):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.get_reply_draft(workspace_id, draft_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.patch("/reply-drafts/{draft_id}")
def update_reply_draft(workspace_id: str, draft_id: str, payload: ReplyDraftUpdateRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.update_reply_draft(workspace_id, draft_id, payload.edited_text)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/reply-drafts/{draft_id}/transform")
def transform_reply_draft(workspace_id: str, draft_id: str, payload: ReplyDraftTransformRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.transform_reply_draft(workspace_id, draft_id, payload.action, tone=payload.tone)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/reply-drafts/{draft_id}/copy")
def mark_draft_copied(workspace_id: str, draft_id: str):
    _require_workspace(workspace_id)
    try:
        draft = WorkflowService.mark_draft_copied(workspace_id, draft_id)
        return {**draft, "notice": "Copied draft text to clipboard. Not sent automatically."}
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/meeting-agenda")
def create_meeting_agenda(workspace_id: str, payload: MeetingAgendaRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.generate_meeting_agenda(
            workspace_id=workspace_id,
            title=payload.title,
            meeting_datetime=payload.meeting_datetime,
            topics=payload.topics,
            participants=payload.participants,
            start_date=payload.start_date,
            end_date=payload.end_date,
            parent_report_id=payload.parent_report_id,
            require_llm=payload.require_llm,
        )
    except ProviderUnavailableError as pe:
        raise HTTPException(status_code=503, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/onboarding-brief")
def create_onboarding_brief(workspace_id: str, payload: OnboardingBriefRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.generate_onboarding_brief(
            workspace_id=workspace_id,
            role=payload.role,
            cutoff_date=payload.cutoff_date,
            parent_report_id=payload.parent_report_id,
            require_llm=payload.require_llm,
        )
    except ProviderUnavailableError as pe:
        raise HTTPException(status_code=503, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/reports")
def list_reports(workspace_id: str, report_type: str | None = Query(None)):
    _require_workspace(workspace_id)
    return WorkflowService.list_reports(workspace_id, report_type=report_type)


@router.get("/reports/{report_id}")
def get_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.get_report(workspace_id, report_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.patch("/reports/{report_id}")
def update_report(workspace_id: str, report_id: str, payload: ReportUpdateRequest):
    _require_workspace(workspace_id)
    try:
        return WorkflowService.update_report(workspace_id, report_id, payload.edited_markdown, title=payload.title)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/reports/{report_id}/export")
def export_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    try:
        rep = WorkflowService.get_report(workspace_id, report_id)
        safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in rep["title"][:48]) or "report"
        return Response(
            content=rep["edited_markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}_v{rep["version"]}.md"'},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
