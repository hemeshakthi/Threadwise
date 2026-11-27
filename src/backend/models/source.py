from pydantic import BaseModel, Field

class SourceResponse(BaseModel):
    id: str
    workspace_id: str
    filename: str
    file_type: str
    mime_type: str
    file_size: int
    content_hash: str
    version: int
    status: str
    error_message: str | None = None
    warning_count: int = 0
    created_at: str
    updated_at: str
    record_count: int = 0

class IngestionJobResponse(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    status: str
    total_records: int
    processed_records: int
    warnings: list[str] = []
    created_at: str
    finished_at: str | None = None

class IngestionReport(BaseModel):
    source_id: str
    filename: str
    file_type: str
    status: str
    total_messages: int = 0
    total_blocks: int = 0
    participants: list[str] = []
    date_range_start: str | None = None
    date_range_end: str | None = None
    warnings: list[str] = []
    is_duplicate: bool = False
