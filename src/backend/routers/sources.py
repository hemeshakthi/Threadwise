from fastapi import APIRouter, HTTPException, UploadFile, File, status, Query
from src.backend.models.source import SourceResponse, SourceVersionResponse, IngestionReport
from src.backend.services.ingestion_service import IngestionService
from src.backend.services.workspace_service import WorkspaceService
from src.backend.services.extraction_service import ExtractionService
from src.backend.services.document_compare_service import DocumentCompareService
from src.backend.database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/sources", tags=["Sources"])

def _require_workspace(workspace_id: str):
    ws = WorkspaceService.get_workspace(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws

@router.post("/upload", response_model=IngestionReport)
async def upload_source(
    workspace_id: str,
    file: UploadFile = File(...),
    version_order_ambiguous: bool = Query(False),
):
    from src.backend.config import settings
    _require_workspace(workspace_id)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file exceeds limit of {settings.MAX_UPLOAD_SIZE_MB}MB.",
            )
        chunks.append(chunk)
    content = b"".join(chunks)
    try:
        report = IngestionService.ingest_file(
            workspace_id=workspace_id,
            filename=file.filename or "uploaded_file",
            file_bytes=content,
            mime_type=file.content_type or "application/octet-stream",
            version_order_ambiguous=version_order_ambiguous,
        )
        if not report.is_duplicate and report.file_type == "whatsapp":
            ExtractionService.run_incremental(workspace_id, source_id=report.source_id)
        return report
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail="Ingestion failed due to an internal processing error.")

@router.get("/documents/search")
def search_workspace_documents(
    workspace_id: str,
    q: str = Query(..., min_length=1),
    file_type: str | None = Query(None),
    limit: int = Query(25, ge=1, le=100),
):
    _require_workspace(workspace_id)
    return {
        "query": q,
        "results": DocumentCompareService.search_documents(
            workspace_id=workspace_id,
            query=q,
            file_type=file_type,
            limit=limit,
        ),
    }

@router.get("/compare")
def compare_source_versions(
    workspace_id: str,
    source_a_id: str = Query(...),
    version_a_id: str | None = Query(None),
    source_b_id: str | None = Query(None),
    version_b_id: str | None = Query(None),
):
    _require_workspace(workspace_id)
    try:
        return DocumentCompareService.compare_versions(
            workspace_id=workspace_id,
            source_a_id=source_a_id,
            version_a_id=version_a_id,
            source_b_id=source_b_id,
            version_b_id=version_b_id,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.get("", response_model=list[SourceResponse])
def list_sources(workspace_id: str):
    _require_workspace(workspace_id)
    return IngestionService.list_sources(workspace_id)

@router.get("/{source_id}", response_model=SourceResponse)
def get_source(workspace_id: str, source_id: str):
    _require_workspace(workspace_id)
    src = IngestionService.get_source(workspace_id, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Source not found")
    return src

@router.get("/{source_id}/versions", response_model=list[SourceVersionResponse])
def list_source_versions(workspace_id: str, source_id: str):
    _require_workspace(workspace_id)
    src = IngestionService.get_source(workspace_id, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Source not found")
    return IngestionService.list_source_versions(workspace_id, source_id)

@router.post("/{source_id}/retry", response_model=IngestionReport)
def retry_source_ingestion(workspace_id: str, source_id: str, version_id: str | None = Query(None)):
    _require_workspace(workspace_id)
    try:
        return IngestionService.retry_source(workspace_id, source_id, version_id=version_id)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

@router.post("/{source_id}/versions/{version_id}/confirm", response_model=SourceResponse)
def confirm_source_version(workspace_id: str, source_id: str, version_id: str):
    _require_workspace(workspace_id)
    try:
        return IngestionService.confirm_authoritative_version(workspace_id, source_id, version_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))

@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(workspace_id: str, source_id: str):
    _require_workspace(workspace_id)
    deleted = IngestionService.delete_source(workspace_id, source_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Source not found")

@router.get("/{source_id}/messages")
def get_source_messages(
    workspace_id: str,
    source_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    sender: str | None = Query(None),
    message_type: str | None = Query(None),
    search: str | None = Query(None),
    version_id: str | None = Query(None)
):
    _require_workspace(workspace_id)
    src = IngestionService.get_source(workspace_id, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Source not found")

    target_version = version_id or src.current_version_id

    clauses = ["workspace_id = ?", "source_id = ?"]
    params: list = [workspace_id, source_id]

    if target_version:
        clauses.append("source_version_id = ?")
        params.append(target_version)
    if sender:
        clauses.append("sender = ?")
        params.append(sender)
    if message_type:
        clauses.append("message_type = ?")
        params.append(message_type)
    if search:
        clauses.append("content LIKE ?")
        params.append(f"%{search}%")

    where_sql = " AND ".join(clauses)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM messages WHERE {where_sql}", params)
        total = cursor.fetchone()[0]

        cursor.execute(
            f"""
            SELECT id, source_id, source_version_id, line_start, line_end,
                   raw_timestamp, occurred_at, parsed_timestamp, recorded_at,
                   sender, content, message_type, is_system, is_media, is_deleted, is_edited
            FROM messages
            WHERE {where_sql}
            ORDER BY line_start ASC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset]
        )
        rows = cursor.fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "messages": [dict(r) for r in rows]
    }

@router.get("/{source_id}/blocks")
def get_source_blocks(
    workspace_id: str,
    source_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    block_type: str | None = Query(None),
    version_id: str | None = Query(None)
):
    _require_workspace(workspace_id)
    src = IngestionService.get_source(workspace_id, source_id)
    if not src:
        raise HTTPException(status_code=404, detail="Source not found")

    target_version = version_id or src.current_version_id
    clauses = ["workspace_id = ?", "source_id = ?"]
    params: list = [workspace_id, source_id]

    if target_version:
        clauses.append("source_version_id = ?")
        params.append(target_version)
    if block_type:
        clauses.append("block_type = ?")
        params.append(block_type)

    where_sql = " AND ".join(clauses)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM document_blocks WHERE {where_sql}", params)
        total = cursor.fetchone()[0]

        cursor.execute(
            f"""
            SELECT id, source_id, source_version_id, block_type, page_number,
                   slide_number, sheet_name, cell_range, heading, content, metadata_json, recorded_at
            FROM document_blocks
            WHERE {where_sql}
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset]
        )
        rows = cursor.fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "blocks": [dict(r) for r in rows]
    }
