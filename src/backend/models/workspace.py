from pydantic import BaseModel, Field
from datetime import datetime

class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)

class WorkspaceUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)

class WorkspaceResponse(BaseModel):
    id: str
    name: str
    description: str | None
    created_at: str
    updated_at: str
    source_count: int = 0
    message_count: int = 0
