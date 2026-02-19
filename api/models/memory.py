from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class MemoryType(str, Enum):
    short_term = "short_term"
    mid_term = "mid_term"
    long_term = "long_term"
    episodic = "episodic"
    semantic = "semantic"


class GraphRef(BaseModel):
    entities: list[dict] = Field(default_factory=list)
    relations: list[dict] = Field(default_factory=list)


class MemoryChunk(BaseModel):
    memory_id: str
    text: str
    score: float
    memory_type: str
    importance: float
    decay_score: float
    created_at: str
    tags: list[str] = Field(default_factory=list)
    conflict_flags: list[dict] = Field(default_factory=list)
    graph_refs: GraphRef = Field(default_factory=GraphRef)


class StoreMemoryRequest(BaseModel):
    text: str = Field(..., max_length=32768, description="Memory content, max 32 KB")
    agent_id: str
    project_id: str
    memory_type: MemoryType = MemoryType.short_term
    importance: float = Field(0.5, ge=0.0, le=1.0)
    tags: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class StoreMemoryResponse(BaseModel):
    memory_id: str
    status: str = "stored"
    conflict_detected: bool = False
    conflict_ids: list[str] = Field(default_factory=list)


class BulkStoreItem(BaseModel):
    text: str = Field(..., max_length=32768)
    memory_type: MemoryType = MemoryType.short_term
    importance: float = Field(0.5, ge=0.0, le=1.0)
    tags: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class BulkStoreRequest(BaseModel):
    agent_id: str
    project_id: str
    memories: list[BulkStoreItem] = Field(..., min_length=1, max_length=100)


class BulkStoreResponse(BaseModel):
    stored: int
    failed: int
    memory_ids: list[str]


class QueryMemoryRequest(BaseModel):
    query: str
    agent_id: str
    project_id: Optional[str] = None
    top_k: int = Field(10, ge=1, le=50)
    memory_types: Optional[list[MemoryType]] = None
    max_tokens: Optional[int] = None
    summarize: bool = False
    include_conflicts: bool = True
    min_score: Optional[float] = Field(None, ge=0.0, le=1.0)


class QueryMemoryResponse(BaseModel):
    results: list[MemoryChunk]
    summary: Optional[str] = None
    total_tokens: int = 0


class UpdateMemoryRequest(BaseModel):
    importance: Optional[float] = Field(None, ge=0.0, le=1.0)
    tags: Optional[list[str]] = None
    metadata: Optional[dict] = None


class DeleteMemoryResponse(BaseModel):
    status: str = "deleted"
    archived: bool = False
