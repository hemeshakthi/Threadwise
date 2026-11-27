from enum import Enum
from typing import Any
from pydantic import BaseModel, Field

class QueryIntent(str, Enum):
    STRUCTURED_STATE = "structured_state"
    DECISION_HISTORY = "decision_history"
    TIMELINE = "timeline"
    LEXICAL_EXACT = "lexical_exact"
    SEMANTIC_DISCUSSION = "semantic_discussion"
    GRAPH_RELATION = "graph_relation"

class TemporalMode(str, Enum):
    CURRENT = "current"
    HISTORICAL = "historical"
    RANGE = "range"

class DateRangeFilter(BaseModel):
    start_iso: str | None = None
    end_iso: str | None = None
    raw_expression: str | None = None

class ParsedQuery(BaseModel):
    raw_question: str
    normalized_query: str
    intent: QueryIntent
    temporal_mode: TemporalMode = TemporalMode.CURRENT
    language: str = "en"  # en | hinglish | mixed
    entities: list[str] = Field(default_factory=list)
    senders: list[str] = Field(default_factory=list)
    date_range: DateRangeFilter | None = None
    quoted_phrases: list[str] = Field(default_factory=list)
    has_negation: bool = False
    has_uncertainty: bool = False
    needs_reranking: bool = False
    source_ids: list[str] | None = None
    source_type: str | None = None

class RetrievalDebugRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    source_ids: list[str] | None = None
    source_type: str | None = None
    sender_filter: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    top_k: int = Field(default=10, ge=1, le=50)
    enable_dense: bool = True
    enable_rerank: bool = True

class RetrievedCandidate(BaseModel):
    evidence_id: str | None = None
    target_type: str  # message | document_block
    source_id: str
    source_filename: str
    message_id: str | None = None
    block_id: str | None = None
    sender: str | None = None
    occurred_at: str | None = None
    raw_timestamp: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    page_number: int | None = None
    slide_number: int | None = None
    sheet_name: str | None = None
    cell_range: str | None = None
    heading: str | None = None
    excerpt: str
    lexical_score: float = 0.0
    dense_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float | None = None
    final_score: float = 0.0
    matched_routes: list[str] = Field(default_factory=list)
    discussion_group_id: str | None = None

class RetrievalStageTiming(BaseModel):
    parse_ms: float = 0.0
    structured_ms: float = 0.0
    lexical_ms: float = 0.0
    dense_ms: float = 0.0
    fusion_ms: float = 0.0
    rerank_ms: float = 0.0
    total_ms: float = 0.0

class RetrievalDebugResponse(BaseModel):
    workspace_id: str
    parsed_query: ParsedQuery
    route_plan: list[str]
    service_status: str = "ok"  # ok | not_yet_available
    structured_hits: list[dict[str, Any]] = Field(default_factory=list)
    candidates: list[RetrievedCandidate] = Field(default_factory=list)
    timing: RetrievalStageTiming
    embedding_model: str
    warnings: list[str] = Field(default_factory=list)
