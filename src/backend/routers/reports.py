from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from src.backend.services.report_service import ReportService
from src.backend.services.workflow_service import WorkflowService
from src.backend.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["Briefings, Handover & Exports"])


def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


class ReportGenerateRequest(BaseModel):
    report_type: str
    title: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    cutoff_date: str | None = None
    source_ids: list[str] | None = None
    role: str = "General Contributor"
    period_days: int = Field(default=7, ge=1, le=365)


class ReportEditRequest(BaseModel):
    edited_markdown: str = Field(..., min_length=1)
    title: str | None = None


@router.get("/report-jobs")
def list_report_jobs(workspace_id: str):
    _require_workspace(workspace_id)
    return ReportService.list_report_jobs(workspace_id)


@router.get("/report-jobs/{job_id}")
def get_report_job(workspace_id: str, job_id: str):
    _require_workspace(workspace_id)
    try:
        return ReportService.get_report_job(workspace_id, job_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/reports/generate")
def generate_report(workspace_id: str, payload: ReportGenerateRequest):
    _require_workspace(workspace_id)
    try:
        return ReportService.generate_report(
            workspace_id=workspace_id,
            report_type=payload.report_type,
            title=payload.title,
            start_date=payload.start_date,
            end_date=payload.end_date,
            cutoff_date=payload.cutoff_date,
            source_ids=payload.source_ids,
            role=payload.role,
            period_days=payload.period_days,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/reports")
def list_reports(
    workspace_id: str,
    report_type: str | None = Query(None),
    include_archived: bool = Query(False),
):
    _require_workspace(workspace_id)
    return ReportService.list_reports(workspace_id, report_type=report_type, include_archived=include_archived)


@router.get("/reports/{report_id}")
def get_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    try:
        return ReportService.get_report(workspace_id, report_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.patch("/reports/{report_id}")
def update_report(workspace_id: str, report_id: str, payload: ReportEditRequest):
    _require_workspace(workspace_id)
    try:
        WorkflowService.update_report(workspace_id, report_id, payload.edited_markdown, title=payload.title)
        return ReportService.get_report(workspace_id, report_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/reports/{report_id}/regenerate")
def regenerate_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    try:
        return ReportService.regenerate_report(workspace_id, report_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/reports/{report_id}/export")
def create_report_export(workspace_id: str, report_id: str, format: str = Query("md")):
    _require_workspace(workspace_id)
    try:
        return ReportService.create_export(workspace_id, report_id, fmt=format)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.get("/reports/{report_id}/export")
def export_report_stream(workspace_id: str, report_id: str, format: str = Query("md")):
    """Creates/persists backend export artifact and streams real file bytes."""
    _require_workspace(workspace_id)
    try:
        meta = ReportService.create_export(workspace_id, report_id, fmt=format)
        ex_row, raw_bytes = ReportService.get_export_file(workspace_id, report_id, meta["id"])
        media_map = {
            "md": "text/markdown; charset=utf-8",
            "pdf": "application/pdf",
            "csv": "text/csv; charset=utf-8",
        }
        return Response(
            content=raw_bytes,
            media_type=media_map.get(meta["format"], "application/octet-stream"),
            headers={"Content-Disposition": f'attachment; filename="{ex_row["filename"]}"'},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.get("/reports/{report_id}/exports/{export_id}/download")
def download_saved_export(workspace_id: str, report_id: str, export_id: str):
    _require_workspace(workspace_id)
    try:
        ex_row, raw_bytes = ReportService.get_export_file(workspace_id, report_id, export_id)
        media_map = {
            "md": "text/markdown; charset=utf-8",
            "pdf": "application/pdf",
            "csv": "text/csv; charset=utf-8",
        }
        return Response(
            content=raw_bytes,
            media_type=media_map.get(ex_row["format"], "application/octet-stream"),
            headers={"Content-Disposition": f'attachment; filename="{ex_row["filename"]}"'},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.post("/reports/{report_id}/archive")
def archive_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    try:
        return ReportService.archive_report(workspace_id, report_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))


@router.delete("/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(workspace_id: str, report_id: str):
    _require_workspace(workspace_id)
    deleted = ReportService.delete_report(workspace_id, report_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Report not found in this workspace")
