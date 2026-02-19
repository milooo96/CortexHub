"""Pydantic models for the /v1/brain/* endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Upload / Ingestion
# ---------------------------------------------------------------------------


class UploadOptions(BaseModel):
    ocr_languages: Optional[str] = None  # override default language pack
    chunk_tokens: int = Field(default=800, ge=100, le=4000)
    overlap_tokens: int = Field(default=120, ge=0, le=500)


class UploadResponse(BaseModel):
    document_id: str
    job_id: str
    filename: str
    size_bytes: int
    status: str = "queued"


# ---------------------------------------------------------------------------
# Ingestion Job
# ---------------------------------------------------------------------------


class IngestionJobResponse(BaseModel):
    job_id: str
    document_id: str
    namespace_id: str
    status: str  # queued | processing | completed | failed
    progress_percent: float
    processed_pages: int
    total_pages: int
    processed_chunks: int
    total_chunks: int
    processed_tokens: int
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Document
# ---------------------------------------------------------------------------


class DocumentResponse(BaseModel):
    document_id: str
    namespace_id: str
    project_id: Optional[str] = None
    agent_id: Optional[str] = None
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    status: str
    total_chunks: int
    total_tokens: int
    ocr_used: bool
    ocr_languages: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    total: int
    offset: int
    limit: int


# ---------------------------------------------------------------------------
# Brain Stats
# ---------------------------------------------------------------------------


class SourceTypeBreakdown(BaseModel):
    text: int = 0
    pdf_text: int = 0
    pdf_ocr: int = 0


class BrainStatsResponse(BaseModel):
    namespace_id: str
    project_id: Optional[str] = None
    total_documents: int
    total_chunks: int
    total_tokens_exact: int
    total_bytes: int
    source_breakdown: SourceTypeBreakdown
    meets_million_target: bool


# ---------------------------------------------------------------------------
# 1M Proof Report
# ---------------------------------------------------------------------------


class TopDocumentEntry(BaseModel):
    document_id: str
    filename: str
    token_count: int
    chunk_count: int


class ProofReport(BaseModel):
    generated_at: datetime
    namespace_id: str
    project_id: Optional[str] = None
    total_tokens_exact: int
    document_count: int
    chunk_count: int
    byte_count: int
    top_documents: list[TopDocumentEntry]
    meets_target: bool
    target_tokens: int
    report_hash_sha256: str


class ProofGenerateRequest(BaseModel):
    project_id: Optional[str] = None
    target_tokens: int = Field(default=1_000_000, ge=1)
