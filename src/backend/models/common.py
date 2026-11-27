from enum import Enum
from typing import Any, Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")

class ExtractionMethod(str, Enum):
    DETERMINISTIC_RULE = "deterministic_rule"
    LLM_STRUCTURED = "llm_structured"
    USER_CORRECTION = "user_correction"
    HYBRID = "hybrid"

class ValidationState(str, Enum):
    UNVERIFIED = "unverified"
    VALIDATED = "validated"
    USER_CONFIRMED = "user_confirmed"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"

class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: Any | None = None
    request_id: str | None = None

class PaginatedResponse(BaseModel, Generic[T]):
    total: int
    limit: int
    offset: int
    items: list[T] = Field(default_factory=list)
