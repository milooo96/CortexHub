from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class StoreResponse(BaseModel):
    memory_id: str
    status: str
    conflict_detected: bool = False
    conflict_ids: list[str] = Field(default_factory=list)


class MemoryResult(BaseModel):
    memory_id: str
    text: str
    score: float
    memory_type: str
    importance: float
    decay_score: float
    created_at: str
    tags: list[str] = Field(default_factory=list)
    conflict_flags: list[Any] = Field(default_factory=list)


class QueryResponse(BaseModel):
    results: list[MemoryResult] = Field(default_factory=list)
    summary: Optional[str] = None
    total_tokens: int = 0


class BulkStoreResponse(BaseModel):
    stored: int
    failed: int
    memory_ids: list[str] = Field(default_factory=list)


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


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    cursor: Optional[str] = None
