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
    current_version_id: str | None = None
    status: str
    interpretation_status: str = "interpreted"
    version_order_ambiguous: bool = False
    error_message: str | None = None
    warning_count: int = 0
    created_at: str
    updated_at: str
    record_count: int = 0

class SourceVersionResponse(BaseModel):
    id: str
    source_id: str
    workspace_id: str
    version_number: int
    content_hash: str
    file_size: int
    storage_path: str
    parser_version: str
    status: str
    is_authoritative: bool = True
    version_order_ambiguous: bool = False
    confirmed_by_user: bool = False
    version_note: str | None = None
    error_message: str | None = None
    warning_count: int = 0
    recorded_at: str

class IngestionJobResponse(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_version_id: str | None = None
    status: str
    total_records: int
    processed_records: int
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    parser_version: str = "1.0"
    created_at: str
    finished_at: str | None = None

class ExtractionRunResponse(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_version_id: str | None = None
    extraction_method: str
    model_version: str
    schema_version: str = "1.0"
    status: str
    items_extracted: int = 0
    error_message: str | None = None
    started_at: str
    finished_at: str | None = None

class IngestionReport(BaseModel):
    source_id: str
    source_version_id: str | None = None
    version_number: int = 1
    filename: str
    file_type: str
    status: str
    interpretation_status: str = "interpreted"
    version_order_ambiguous: bool = False
    total_messages: int = 0
    total_blocks: int = 0
    participants: list[str] = Field(default_factory=list)
    date_range_start: str | None = None
    date_range_end: str | None = None
    warnings: list[str] = Field(default_factory=list)
    is_duplicate: bool = False
