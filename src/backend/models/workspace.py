from pydantic import BaseModel, Field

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

class WorkspaceSettings(BaseModel):
    workspace_id: str
    default_language: str = "auto"
    external_search_enabled: bool = False
    llm_provider: str | None = None
    embedding_model: str | None = None
    stale_source_threshold_days: int | None = None
    schema_version: str = "1.0"
    updated_at: str

class WorkspaceSettingsUpdate(BaseModel):
    default_language: str | None = Field(None, pattern="^(auto|en|hinglish)$")
    external_search_enabled: bool | None = None
    llm_provider: str | None = None
    embedding_model: str | None = None
    stale_source_threshold_days: int | None = Field(None, ge=0, le=3650)
