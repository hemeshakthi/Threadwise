from pydantic import BaseModel, Field, model_validator

class EvidenceReferenceCreate(BaseModel):
    source_id: str
    message_id: str | None = None
    block_id: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    excerpt: str | None = None

    @model_validator(mode="after")
    def validate_target_exclusivity(self):
        if bool(self.message_id) == bool(self.block_id):
            raise ValueError("Exactly one of 'message_id' or 'block_id' must be provided.")
        return self

class EvidenceReferenceResponse(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_version_id: str | None = None
    message_id: str | None = None
    block_id: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    excerpt: str
    recorded_at: str

class ResolvedCitation(BaseModel):
    evidence_id: str
    workspace_id: str
    source_id: str
    source_filename: str
    source_version: int
    file_type: str
    target_type: str  # "message" | "document_block"
    exact_excerpt: str
    recorded_at: str

    # Message fields
    message_id: str | None = None
    sender: str | None = None
    raw_timestamp: str | None = None
    occurred_at: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    is_edited: bool = False
    is_deleted: bool = False
    is_media: bool = False

    # Document block fields
    block_id: str | None = None
    block_type: str | None = None
    page_number: int | None = None
    slide_number: int | None = None
    sheet_name: str | None = None
    cell_range: str | None = None
    heading: str | None = None
