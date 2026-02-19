"""
Brain endpoints: document upload, ingestion tracking, stats, and 1M proof.

Routes:
  POST   /v1/brain/upload                    → UploadResponse (201)
  GET    /v1/brain/jobs/{job_id}             → IngestionJobResponse (200)
  GET    /v1/brain/documents                 → DocumentListResponse (200)
  GET    /v1/brain/documents/{document_id}   → DocumentResponse (200)
  DELETE /v1/brain/documents/{document_id}   → {"status": "deleted"} (200)
  GET    /v1/brain/stats                     → BrainStatsResponse (200)
  POST   /v1/brain/proof/generate            → ProofReport (200)
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.db.postgres import Document, DocumentChunk, IngestionJob, get_db
from api.dependencies import get_namespace_id, get_vector_store
from api.models.brain import (
    BrainStatsResponse,
    DocumentListResponse,
    DocumentResponse,
    IngestionJobResponse,
    ProofGenerateRequest,
    ProofReport,
    SourceTypeBreakdown,
    TopDocumentEntry,
    UploadResponse,
)
from workers.tasks.document_ingest import run_document_ingest

router = APIRouter(tags=["brain"])
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _doc_to_response(doc: Document, namespace_id: str) -> DocumentResponse:
    return DocumentResponse(
        document_id=doc.id,
        namespace_id=namespace_id,
        project_id=doc.project_id,
        agent_id=doc.agent_id,
        filename=doc.filename,
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        sha256=doc.sha256,
        status=doc.status,
        total_chunks=doc.total_chunks,
        total_tokens=doc.total_tokens,
        ocr_used=doc.ocr_used,
        ocr_languages=doc.ocr_languages,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _job_to_response(job: IngestionJob) -> IngestionJobResponse:
    return IngestionJobResponse(
        job_id=job.id,
        document_id=job.document_id,
        namespace_id=job.namespace_id,
        status=job.status,
        progress_percent=job.progress_percent,
        processed_pages=job.processed_pages,
        total_pages=job.total_pages,
        processed_chunks=job.processed_chunks,
        total_chunks=job.total_chunks,
        processed_tokens=job.processed_tokens,
        started_at=job.started_at,
        finished_at=job.finished_at,
        error_message=job.error_message,
        created_at=job.created_at,
    )


# ---------------------------------------------------------------------------
# POST /v1/brain/upload
# ---------------------------------------------------------------------------


@router.post(
    "/brain/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    project_id: Optional[str] = Form(default=None),
    agent_id: Optional[str] = Form(default=None),
    ocr_languages: Optional[str] = Form(default=None),
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> UploadResponse:
    # Validate file size
    max_bytes = settings.UPLOAD_MAX_MB * 1024 * 1024
    file_bytes = await file.read()
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.UPLOAD_MAX_MB} MB.",
        )
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file is empty.",
        )

    sha256 = _sha256_bytes(file_bytes)
    filename = file.filename or "upload.bin"
    mime_type = file.content_type or "application/octet-stream"

    # Idempotency: return existing document if same hash+project+namespace
    existing_stmt = select(Document).where(
        Document.namespace_id == namespace_id,
        Document.sha256 == sha256,
        Document.project_id == project_id,
    )
    existing_result = await db.execute(existing_stmt)
    existing_doc = existing_result.scalar_one_or_none()
    if existing_doc is not None:
        # Find latest job for this document
        job_stmt = (
            select(IngestionJob)
            .where(IngestionJob.document_id == existing_doc.id)
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )
        job_result = await db.execute(job_stmt)
        existing_job = job_result.scalar_one_or_none()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Document already exists in this namespace/project.",
                "document_id": existing_doc.id,
                "job_id": existing_job.id if existing_job else None,
                "status": existing_doc.status,
            },
        )

    # Create staging directory + write file
    job_id = str(uuid.uuid4())
    staging_dir = Path(settings.UPLOAD_STAGING_DIR) / job_id
    staging_dir.mkdir(parents=True, exist_ok=True)
    staging_file = staging_dir / filename
    staging_file.write_bytes(file_bytes)

    # Persist document row
    doc_id = str(uuid.uuid4())
    doc = Document(
        id=doc_id,
        namespace_id=namespace_id,
        project_id=project_id,
        agent_id=agent_id,
        filename=filename,
        mime_type=mime_type,
        size_bytes=len(file_bytes),
        sha256=sha256,
        status="queued",
        ocr_languages=ocr_languages or settings.OCR_LANGUAGES,
    )
    db.add(doc)

    # Persist job row
    job = IngestionJob(
        id=job_id,
        document_id=doc_id,
        namespace_id=namespace_id,
        status="queued",
    )
    db.add(job)
    await db.commit()

    # Enqueue Celery task
    try:
        run_document_ingest.delay(job_id)
    except Exception as exc:
        logger.warning("brain.upload.celery_dispatch_failed job_id=%s reason=%s", job_id, exc)

    return UploadResponse(
        document_id=doc_id,
        job_id=job_id,
        filename=filename,
        size_bytes=len(file_bytes),
        status="queued",
    )


# ---------------------------------------------------------------------------
# GET /v1/brain/jobs/{job_id}
# ---------------------------------------------------------------------------


@router.get(
    "/brain/jobs/{job_id}",
    response_model=IngestionJobResponse,
    status_code=status.HTTP_200_OK,
)
async def get_job(
    job_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> IngestionJobResponse:
    job = await db.get(IngestionJob, job_id)
    if job is None or job.namespace_id != namespace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion job not found."
        )
    return _job_to_response(job)


# ---------------------------------------------------------------------------
# GET /v1/brain/documents
# ---------------------------------------------------------------------------


@router.get(
    "/brain/documents",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_documents(
    project_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> DocumentListResponse:
    stmt = select(Document).where(Document.namespace_id == namespace_id)
    if project_id:
        stmt = stmt.where(Document.project_id == project_id)
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await db.execute(count_stmt)
    total = total_result.scalar_one()

    stmt = stmt.order_by(Document.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(stmt)
    docs = result.scalars().all()

    return DocumentListResponse(
        documents=[_doc_to_response(d, namespace_id) for d in docs],
        total=total,
        offset=offset,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# GET /v1/brain/documents/{document_id}
# ---------------------------------------------------------------------------


@router.get(
    "/brain/documents/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document(
    document_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    doc = await db.get(Document, document_id)
    if doc is None or doc.namespace_id != namespace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )
    return _doc_to_response(doc, namespace_id)


# ---------------------------------------------------------------------------
# DELETE /v1/brain/documents/{document_id}
# ---------------------------------------------------------------------------


@router.delete(
    "/brain/documents/{document_id}",
    status_code=status.HTTP_200_OK,
)
async def delete_document(
    document_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
    vector_store=Depends(get_vector_store),
) -> dict:
    doc = await db.get(Document, document_id)
    if doc is None or doc.namespace_id != namespace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Document not found."
        )

    # Fetch all chunk memory_ids to delete from Qdrant
    chunks_stmt = select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    chunks_result = await db.execute(chunks_stmt)
    chunks = chunks_result.scalars().all()

    for chunk in chunks:
        try:
            await vector_store.delete(namespace_id=namespace_id, memory_id=chunk.memory_id)
        except Exception as exc:
            logger.warning(
                "brain.delete.qdrant_failed memory_id=%s reason=%s", chunk.memory_id, exc
            )

    # Delete DB rows (chunks + jobs cascade from document)
    await db.execute(
        delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )
    await db.execute(
        delete(IngestionJob).where(IngestionJob.document_id == document_id)
    )
    await db.delete(doc)
    await db.commit()

    return {"status": "deleted", "document_id": document_id}


# ---------------------------------------------------------------------------
# GET /v1/brain/stats
# ---------------------------------------------------------------------------


@router.get(
    "/brain/stats",
    response_model=BrainStatsResponse,
    status_code=status.HTTP_200_OK,
)
async def get_brain_stats(
    project_id: Optional[str] = Query(default=None),
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> BrainStatsResponse:
    # Aggregate document-level stats
    doc_stmt = select(
        func.count(Document.id),
        func.coalesce(func.sum(Document.total_tokens), 0),
        func.coalesce(func.sum(Document.size_bytes), 0),
    ).where(
        Document.namespace_id == namespace_id,
        Document.status == "completed",
    )
    if project_id:
        doc_stmt = doc_stmt.where(Document.project_id == project_id)

    doc_result = await db.execute(doc_stmt)
    total_documents, total_tokens_exact, total_bytes = doc_result.one()

    # Total chunks
    chunk_stmt = select(func.count(DocumentChunk.id)).where(
        DocumentChunk.namespace_id == namespace_id,
    )
    if project_id:
        chunk_stmt = chunk_stmt.where(DocumentChunk.project_id == project_id)
    chunk_result = await db.execute(chunk_stmt)
    total_chunks = chunk_result.scalar_one()

    # Source type breakdown
    breakdown_stmt = select(
        DocumentChunk.source_type,
        func.count(DocumentChunk.id),
    ).where(DocumentChunk.namespace_id == namespace_id)
    if project_id:
        breakdown_stmt = breakdown_stmt.where(DocumentChunk.project_id == project_id)
    breakdown_stmt = breakdown_stmt.group_by(DocumentChunk.source_type)
    breakdown_result = await db.execute(breakdown_stmt)
    breakdown_rows = breakdown_result.all()

    breakdown = SourceTypeBreakdown()
    for source_type, count in breakdown_rows:
        if source_type == "text":
            breakdown.text = count
        elif source_type == "pdf_text":
            breakdown.pdf_text = count
        elif source_type == "pdf_ocr":
            breakdown.pdf_ocr = count

    return BrainStatsResponse(
        namespace_id=namespace_id,
        project_id=project_id,
        total_documents=total_documents,
        total_chunks=total_chunks,
        total_tokens_exact=total_tokens_exact,
        total_bytes=total_bytes,
        source_breakdown=breakdown,
        meets_million_target=total_tokens_exact >= 1_000_000,
    )


# ---------------------------------------------------------------------------
# POST /v1/brain/proof/generate
# ---------------------------------------------------------------------------


@router.post(
    "/brain/proof/generate",
    response_model=ProofReport,
    status_code=status.HTTP_200_OK,
)
async def generate_proof(
    body: ProofGenerateRequest,
    namespace_id: str = Depends(get_namespace_id),
    db: AsyncSession = Depends(get_db),
) -> ProofReport:
    project_id = body.project_id
    target_tokens = body.target_tokens

    # Aggregate totals
    doc_stmt = select(
        func.count(Document.id),
        func.coalesce(func.sum(Document.total_tokens), 0),
        func.coalesce(func.sum(Document.size_bytes), 0),
    ).where(
        Document.namespace_id == namespace_id,
        Document.status == "completed",
    )
    if project_id:
        doc_stmt = doc_stmt.where(Document.project_id == project_id)

    doc_result = await db.execute(doc_stmt)
    doc_count, total_tokens, total_bytes = doc_result.one()

    chunk_stmt = select(func.count(DocumentChunk.id)).where(
        DocumentChunk.namespace_id == namespace_id
    )
    if project_id:
        chunk_stmt = chunk_stmt.where(DocumentChunk.project_id == project_id)
    chunk_count = (await db.execute(chunk_stmt)).scalar_one()

    # Top documents by token count
    top_docs_stmt = (
        select(Document.id, Document.filename, Document.total_tokens, Document.total_chunks)
        .where(
            Document.namespace_id == namespace_id,
            Document.status == "completed",
        )
        .order_by(Document.total_tokens.desc())
        .limit(10)
    )
    if project_id:
        top_docs_stmt = top_docs_stmt.where(Document.project_id == project_id)
    top_docs_result = await db.execute(top_docs_stmt)
    top_doc_rows = top_docs_result.all()

    top_documents = [
        TopDocumentEntry(
            document_id=row.id,
            filename=row.filename,
            token_count=row.total_tokens,
            chunk_count=row.total_chunks,
        )
        for row in top_doc_rows
    ]

    generated_at = _now()
    meets_target = total_tokens >= target_tokens

    # Build deterministic hash over report content
    report_payload = {
        "generated_at": generated_at.isoformat(),
        "namespace_id": namespace_id,
        "project_id": project_id,
        "total_tokens_exact": total_tokens,
        "document_count": doc_count,
        "chunk_count": chunk_count,
        "byte_count": total_bytes,
        "target_tokens": target_tokens,
        "meets_target": meets_target,
        "top_documents": [t.model_dump() for t in top_documents],
    }
    report_json = json.dumps(report_payload, sort_keys=True, default=str)
    report_hash = hashlib.sha256(report_json.encode("utf-8")).hexdigest()

    return ProofReport(
        generated_at=generated_at,
        namespace_id=namespace_id,
        project_id=project_id,
        total_tokens_exact=total_tokens,
        document_count=doc_count,
        chunk_count=chunk_count,
        byte_count=total_bytes,
        top_documents=top_documents,
        meets_target=meets_target,
        target_tokens=target_tokens,
        report_hash_sha256=report_hash,
    )
