from enum import Enum
from pydantic import BaseModel, Field
from src.backend.models.evidence import ResolvedCitation

class AnswerStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    PARTIAL = "PARTIAL"
    NOT_FOUND = "NOT_FOUND"

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None
    source_ids: list[str] | None = None
    language_preference: str = Field(default="auto", pattern="^(auto|en|hinglish)$")
    as_of_date: str | None = None

class AnswerClaim(BaseModel):
    claim_text: str
    evidence_ids: list[str] = Field(default_factory=list)
    epistemic_status: str = "confirmed"  # confirmed | in_progress | blocked | unconfirmed | unassigned | superseded | not_mentioned

class AskResponse(BaseModel):
    session_id: str
    turn_id: str
    answer_id: str
    question: str
    resolved_question: str
    answer_text: str
    result_status: AnswerStatus
    language: str
    confidence: float
    route_used: list[str] = Field(default_factory=list)
    claims: list[AnswerClaim] = Field(default_factory=list)
    citations: list[ResolvedCitation] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    related_context: list[ResolvedCitation] = Field(default_factory=list)
    next_actions: list[dict[str, str]] = Field(default_factory=list)
    clarification_needed: bool = False
    created_at: str

class SessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)

class SessionSummary(BaseModel):
    id: str
    workspace_id: str
    title: str | None
    turn_count: int = 0
    created_at: str
    updated_at: str

class TurnWithAnswer(BaseModel):
    turn_id: str
    question: str
    answer: AskResponse | None = None
    created_at: str

class SessionDetailResponse(BaseModel):
    id: str
    workspace_id: str
    title: str | None
    turns: list[TurnWithAnswer] = Field(default_factory=list)
    created_at: str
    updated_at: str

class FeedbackRequest(BaseModel):
    feedback_type: str = Field(..., pattern="^(helpful|wrong_answer|wrong_citation)$")
    evidence_id: str | None = None
    reason: str | None = Field(default=None, max_length=1000)

class FeedbackResponse(BaseModel):
    id: str
    workspace_id: str
    answer_id: str
    feedback_type: str
    evidence_id: str | None = None
    reason: str | None = None
    created_at: str
