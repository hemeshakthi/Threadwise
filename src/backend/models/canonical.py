from pydantic import BaseModel, Field
from src.backend.models.common import ExtractionMethod, ValidationState

class ProvenanceMixin(BaseModel):
    workspace_id: str
    occurred_at: str
    recorded_at: str
    valid_from: str
    valid_to: str | None = None
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC_RULE
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    validation_state: ValidationState = ValidationState.UNVERIFIED
    is_user_confirmed: bool = False
    schema_version: str = "1.0"

class Entity(BaseModel):
    id: str
    workspace_id: str
    canonical_name: str
    entity_type: str  # person, technology, module, system, organization
    aliases: list[str] = Field(default_factory=list)
    extraction_method: str = "deterministic_rule"
    confidence: float = 1.0
    validation_state: str = "validated"
    schema_version: str = "1.0"
    occurred_at: str | None = None
    recorded_at: str

class EntityMention(BaseModel):
    id: str
    workspace_id: str
    entity_id: str
    evidence_id: str
    mention_text: str
    occurred_at: str | None = None
    recorded_at: str

class TaskEventCreate(BaseModel):
    task_id: str | None = None
    event_type: str  # CREATED, ASSIGNED, REASSIGNED, PROGRESS_UPDATED, COMPLETED, BLOCKED, UNASSIGNED, USER_CORRECTED
    title: str
    normalized_title: str | None = None
    owner_entity_id: str | None = None
    owner_name: str | None = None
    status_value: str  # open, assigned, in_progress, completed, pending, blocked, unassigned, unknown
    commitment_date: str | None = None
    description: str | None = None
    occurred_at: str
    source_id: str
    evidence_id: str
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC_RULE
    confidence: float = 1.0
    validation_state: ValidationState = ValidationState.VALIDATED
    is_user_confirmed: bool = False

class TaskEventResponse(ProvenanceMixin):
    id: str
    task_id: str
    event_type: str
    title: str
    owner_entity_id: str | None = None
    owner_name: str | None = None
    status_value: str
    commitment_date: str | None = None
    description: str | None = None
    superseded_by_event_id: str | None = None
    source_id: str
    evidence_id: str

class TaskProjectionResponse(ProvenanceMixin):
    id: str
    title: str
    normalized_title: str
    current_owner_entity_id: str | None = None
    current_owner_name: str | None = None
    current_status: str
    commitment_date: str | None = None
    blocker_summary: str | None = None
    latest_event_id: str | None = None
    has_conflict: bool = False
    conflict_notes: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

class TaskCorrectionRequest(BaseModel):
    owner_name: str | None = None
    status_value: str
    commitment_date: str | None = None
    reason: str
    evidence_id: str
    actor: str = "user"

class DecisionEventCreate(BaseModel):
    decision_id: str | None = None
    event_type: str  # PROPOSED, DISCUSSED, CONFIRMED, SUPERSEDED, REOPENED, REJECTED, USER_CORRECTED
    topic: str
    decision_text: str
    proposed_by: str | None = None
    confirmed_by: list[str] = Field(default_factory=list)
    status_value: str  # proposed, discussing, confirmed, superseded, rejected, reopened
    supersedes_decision_id: str | None = None
    occurred_at: str
    source_id: str
    evidence_id: str
    extraction_method: ExtractionMethod = ExtractionMethod.DETERMINISTIC_RULE
    confidence: float = 1.0
    validation_state: ValidationState = ValidationState.VALIDATED
    is_user_confirmed: bool = False

class DecisionEventResponse(ProvenanceMixin):
    id: str
    decision_id: str
    event_type: str
    topic: str
    decision_text: str
    proposed_by: str | None = None
    confirmed_by: list[str] = Field(default_factory=list)
    status_value: str
    supersedes_decision_id: str | None = None
    superseded_by_event_id: str | None = None
    source_id: str
    evidence_id: str

class DecisionProjectionResponse(ProvenanceMixin):
    id: str
    topic: str
    normalized_topic: str
    current_decision_text: str
    current_status: str
    proposed_by: str | None = None
    confirmed_by: list[str] = Field(default_factory=list)
    superseded_by_decision_id: str | None = None
    latest_event_id: str | None = None
    has_conflict: bool = False
    conflict_notes: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

class DecisionCorrectionRequest(BaseModel):
    decision_text: str
    status_value: str
    reason: str
    evidence_id: str
    actor: str = "user"

class MilestoneResponse(ProvenanceMixin):
    id: str
    title: str
    target_date_raw: str | None = None
    target_date_iso: str | None = None
    actual_date_iso: str | None = None
    status: str
    source_id: str
    evidence_id: str

class DependencyEdgeResponse(ProvenanceMixin):
    id: str
    from_task_id: str
    to_task_id: str
    dependency_type: str
    rationale: str | None = None
    source_id: str
    evidence_id: str

class GraphRelationResponse(ProvenanceMixin):
    id: str
    subject_entity_id: str
    predicate: str
    object_entity_id: str
    source_id: str
    evidence_id: str

class QuerySessionResponse(BaseModel):
    id: str
    workspace_id: str
    title: str | None = None
    created_at: str
    updated_at: str

class QueryTurnResponse(BaseModel):
    id: str
    session_id: str
    workspace_id: str
    question: str
    language: str
    route_selected: str | None = None
    created_at: str

class AnswerResponse(BaseModel):
    id: str
    turn_id: str
    workspace_id: str
    answer_text: str
    result_status: str
    language: str
    confidence: float
    schema_version: str = "1.0"
    created_at: str

class AnswerEvidenceResponse(BaseModel):
    id: str
    answer_id: str
    workspace_id: str
    evidence_id: str
    claim_text: str | None = None
    relevance_score: float = 1.0

class UserFeedbackCreate(BaseModel):
    answer_id: str
    evidence_id: str | None = None
    rating: int = Field(..., ge=-1, le=1)
    correction_text: str | None = None

class ReportResponse(BaseModel):
    id: str
    workspace_id: str
    report_type: str
    title: str
    content_markdown: str
    evidence_ids: list[str] = Field(default_factory=list)
    schema_version: str = "1.0"
    created_at: str

class AuditEventResponse(BaseModel):
    id: str
    workspace_id: str
    actor: str
    action: str
    target_type: str
    target_id: str
    previous_state_json: str | None = None
    new_state_json: str | None = None
    reason: str | None = None
    recorded_at: str

class OwnerSummaryResponse(BaseModel):
    owner_name: str
    assigned_tasks: list[TaskProjectionResponse] = Field(default_factory=list)
    completed_count: int = 0
    in_progress_count: int = 0
    unconfirmed_count: int = 0
    blocked_count: int = 0

class UnresolvedItemsResponse(BaseModel):
    workspace_id: str
    unassigned_tasks: list[TaskProjectionResponse] = Field(default_factory=list)
    proposed_tasks: list[TaskProjectionResponse] = Field(default_factory=list)
    unconfirmed_completions: list[TaskProjectionResponse] = Field(default_factory=list)
    conflicting_tasks: list[TaskProjectionResponse] = Field(default_factory=list)
    unresolved_decisions: list[DecisionProjectionResponse] = Field(default_factory=list)
    unresolved_extraction_notes: list[str] = Field(default_factory=list)

class ExtractionRequest(BaseModel):
    source_id: str | None = None
    reconcile: bool = False

class ExtractionRunDetail(BaseModel):
    id: str
    workspace_id: str
    source_id: str
    source_version_id: str | None = None
    extraction_method: str
    model_version: str
    schema_version: str
    status: str
    items_extracted: int = 0
    unresolved_records: list[dict] = Field(default_factory=list)
    error_message: str | None = None
    started_at: str
    finished_at: str | None = None
