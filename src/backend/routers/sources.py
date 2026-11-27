from fastapi import APIRouter, HTTPException, UploadFile, File, status, Query
from src.backend.models.source import SourceResponse, IngestionReport
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.workspace_service import WorkspaceService
from src.backend.database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/sources", tags=["Sources"])

@router.post("/upload", response_model=IngestionReport)
async def upload_source(workspace_id: str, file: UploadFile = File(...)):
    # Verify workspace exists
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")

    content = await file.read()
    try:
        report = IngestionService.ingest_file(
            workspace_id=workspace_id,
            filename=file.filename or "uploaded_file",
            file_bytes=content,
            mime_type=file.content_type or "application/octet-stream"
        )
        return report
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(e)}")

@router.get("", response_model=list[SourceResponse])
def list_sources(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return IngestionService.list_sources(workspace_id)

@router.get("/{source_id}", response_model=SourceResponse)
def get_source(workspace_id: str, source_id: str):
    src = IngestionService.get_source(workspace_id, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Source not found")
    return src

@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(workspace_id: str, source_id: str):
    deleted = IngestionService.delete_source(workspace_id, source_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Source not found")

@router.get("/{source_id}/messages")
def get_source_messages(
    workspace_id: str,
    source_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0)
):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, line_start, line_end, raw_timestamp, parsed_timestamp,
                   sender, content, message_type, is_system, is_media, is_deleted, is_edited
            FROM messages
            WHERE workspace_id = ? AND source_id = ?
            ORDER BY line_start ASC
            LIMIT ? OFFSET ?
            """,
            (workspace_id, source_id, limit, offset)
        )
        rows = cursor.fetchall()

        cursor.execute("SELECT COUNT(*) FROM messages WHERE workspace_id = ? AND source_id = ?", (workspace_id, source_id))
        total = cursor.fetchone()[0]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "messages": [dict(r) for r in rows]
    }
