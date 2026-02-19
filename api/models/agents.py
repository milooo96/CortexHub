from typing import Optional

from pydantic import BaseModel, Field


class CreateAgentRequest(BaseModel):
    name: str
    project_id: Optional[str] = None
    framework: Optional[str] = None


class UpdateAgentRequest(BaseModel):
    name: Optional[str] = None
    project_id: Optional[str] = None
    framework: Optional[str] = None


class AgentResponse(BaseModel):
    id: str
    namespace_id: str
    project_id: Optional[str]
    name: str
    framework: Optional[str]
    created_at: str


class CreateProjectRequest(BaseModel):
    name: str
    domain: Optional[str] = None
    conflict_strategy: str = Field(
        "LATEST_WINS",
        pattern="^(LATEST_WINS|HIGHEST_SCORE|KEEP_BOTH|MANUAL)$",
    )


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    conflict_strategy: Optional[str] = Field(
        None,
        pattern="^(LATEST_WINS|HIGHEST_SCORE|KEEP_BOTH|MANUAL)$",
    )


class ProjectResponse(BaseModel):
    id: str
    namespace_id: str
    name: str
    domain: Optional[str]
    conflict_strategy: str
    created_at: str


class GraphUpdateRequest(BaseModel):
    agent_id: str
    project_id: str
    entities: list[dict] = Field(default_factory=list)
    relations: list[dict] = Field(default_factory=list)


class GraphUpdateResponse(BaseModel):
    status: str = "updated"
    nodes_created: int = 0
    edges_created: int = 0


class TraverseResponse(BaseModel):
    nodes: list[dict] = Field(default_factory=list)
    edges: list[dict] = Field(default_factory=list)


class SummarizeRequest(BaseModel):
    memory_ids: list[str] = Field(..., min_length=1, max_length=100)
    agent_id: str
    level: str = Field("standard", pattern="^(brief|standard|detailed)$")
    target_tokens: Optional[int] = Field(None, gt=0)


class SummarizeResponse(BaseModel):
    summary: str
    source_count: int


class ApiKeyCreateRequest(BaseModel):
    name: str
    scopes: list[str] = Field(default_factory=lambda: ["read", "write"])
    namespace_id: Optional[str] = None
    expires_in_days: Optional[int] = Field(None, ge=1)


class ApiKeyResponse(BaseModel):
    id: str
    namespace_id: str
    name: str
    key: Optional[str] = None
    scopes: list[str]
    created_at: str
    last_used: Optional[str] = None
    revoked_at: Optional[str] = None
    expires_at: Optional[str] = None


class AuditEvent(BaseModel):
    id: str
    namespace_id: str
    agent_id: Optional[str]
    action: str
    resource_id: Optional[str]
    metadata: dict
    ts: str


class UsageEventResponse(BaseModel):
    id: str
    namespace_id: str
    agent_id: Optional[str]
    project_id: Optional[str]
    event_type: str
    units: int
    metadata: dict
    ts: str
