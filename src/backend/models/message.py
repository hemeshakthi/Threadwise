from pydantic import BaseModel, Field
from typing import Any

class ChatMessage(BaseModel):
    id: str | None = None
    line_start: int
    line_end: int
    raw_timestamp: str
    parsed_timestamp: str | None = None
    sender: str | None = None
    content: str
    message_type: str = "text"  # text, system, media_omitted, deleted, edited
    is_system: bool = False
    is_media: bool = False
    is_deleted: bool = False
    is_edited: bool = False
    reply_to: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

class DocumentBlock(BaseModel):
    id: str | None = None
    block_type: str  # paragraph, heading, slide, sheet_row, table_cell, markdown_section
    page_number: int | None = None
    slide_number: int | None = None
    sheet_name: str | None = None
    cell_range: str | None = None
    heading: str | None = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)

class ParserResult(BaseModel):
    source_type: str  # whatsapp, pdf, docx, pptx, xlsx, csv, markdown, text
    messages: list[ChatMessage] = Field(default_factory=list)
    blocks: list[DocumentBlock] = Field(default_factory=list)
    total_lines: int = 0
    participants: list[str] = Field(default_factory=list)
    date_range_start: str | None = None
    date_range_end: str | None = None
    warnings: list[str] = Field(default_factory=list)
    skipped_records: int = 0
    interpretation_status: str = "interpreted"
