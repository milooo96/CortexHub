"""
Celery task: run_document_ingest

Reads the uploaded file from staging, extracts text (with optional OCR),
chunks it with exact token counts, stores each chunk in Qdrant, and writes
DocumentChunk rows to PostgreSQL.  Updates IngestionJob progress throughout.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from api.config import settings
from api.db.postgres import Document, DocumentChunk, IngestionJob
from api.services.document_processor import DocumentProcessor
from api.services.embedding import EmbeddingService
from api.services.tokenizer import TokenizerService
from api.services.vector_store import VectorStoreService
from workers.celery_app import celery_app

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _make_engine():
    return create_async_engine(
        settings.resolved_postgres_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
    )


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------


async def _run_ingest(job_id: str) -> None:
    engine = _make_engine()
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # --- Load job + document ---
    async with session_factory() as session:
        job_row = await session.get(IngestionJob, job_id)
        if job_row is None:
            logger.error("ingest.job_not_found job_id=%s", job_id)
            await engine.dispose()
            return

        doc_row = await session.get(Document, job_row.document_id)
        if doc_row is None:
            logger.error("ingest.document_not_found doc_id=%s", job_row.document_id)
            await engine.dispose()
            return

        namespace_id = job_row.namespace_id
        project_id = doc_row.project_id
        agent_id = doc_row.agent_id
        staging_path = Path(settings.UPLOAD_STAGING_DIR) / job_id / doc_row.filename

        # Mark job as processing
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job_id)
            .values(status="processing", started_at=_now())
        )
        await session.execute(
            update(Document)
            .where(Document.id == doc_row.id)
            .values(status="processing")
        )
        await session.commit()

    # --- Read file ---
    if not staging_path.exists():
        async with session_factory() as session:
            await session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id)
                .values(
                    status="failed",
                    finished_at=_now(),
                    error_message=f"Staging file not found: {staging_path}",
                )
            )
            await session.execute(
                update(Document)
                .where(Document.id == doc_row.id)
                .values(status="failed", error_message="Staging file not found")
            )
            await session.commit()
        await engine.dispose()
        return

    file_bytes = staging_path.read_bytes()

    # --- Prepare extraction ---
    ocr_languages = doc_row.ocr_languages or settings.OCR_LANGUAGES
    processor = DocumentProcessor(
        ocr_enabled=settings.OCR_ENABLED,
        ocr_languages=ocr_languages,
        ocr_dpi=settings.OCR_DPI,
        text_density_threshold=settings.OCR_TEXT_DENSITY_THRESHOLD,
    )
    total_pages = processor.total_pages(file_bytes, doc_row.filename)
    async with session_factory() as session:
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job_id)
            .values(total_pages=total_pages)
        )
        await session.commit()

    # --- Tokenizer + chunker ---
    tokenizer = TokenizerService(
        encoding=settings.TOKENIZER_ENCODING,
        model_override=settings.TOKENIZER_MODEL_OVERRIDE,
    )

    # --- Embedding + vector store ---
    embedding_service = EmbeddingService(settings)
    await embedding_service.initialize()

    vector_store = VectorStoreService(settings, embedding_service)
    await vector_store.initialize()

    # --- Process page by page ---
    total_chunks_stored = 0
    total_tokens_stored = 0
    ocr_used = False
    chunk_rows: list[dict] = []

    for page_result in processor.iter_pages(file_bytes, doc_row.filename):
        if page_result.source_type == "pdf_ocr":
            ocr_used = True

        if page_result.text.strip():
            # Chunk the page text
            text_chunks = tokenizer.chunk_text(
                page_result.text,
                chunk_tokens=800,
                overlap_tokens=120,
            )

            for chunk_text in text_chunks:
                if not chunk_text.strip():
                    continue

                token_count = tokenizer.count(chunk_text)
                char_count = len(chunk_text)

                # Enrich metadata for Qdrant payload
                metadata = {
                    "source": doc_row.filename,
                    "document_id": doc_row.id,
                    "chunk_index": total_chunks_stored,
                    "page_number": page_result.page_number,
                    "source_type": page_result.source_type,
                    "token_count": token_count,
                    "char_count": char_count,
                    "ingested_at": _now().isoformat(),
                }

                try:
                    store_result = await vector_store.store(
                        namespace_id=namespace_id,
                        agent_id=agent_id or "brain-ingest",
                        project_id=project_id or "",
                        text=chunk_text,
                        memory_type="long_term",
                        importance=0.7,
                        tags=["brain", "document", doc_row.filename],
                        metadata=metadata,
                    )
                    memory_id = store_result["memory_id"]
                except Exception as exc:
                    logger.warning(
                        "ingest.chunk_store_failed job_id=%s chunk=%d reason=%s",
                        job_id,
                        total_chunks_stored,
                        exc,
                    )
                    continue

                chunk_rows.append(
                    {
                        "id": str(uuid.uuid4()),
                        "document_id": doc_row.id,
                        "namespace_id": namespace_id,
                        "project_id": project_id,
                        "agent_id": agent_id,
                        "memory_id": memory_id,
                        "chunk_index": total_chunks_stored,
                        "page_number": page_result.page_number,
                        "token_count": token_count,
                        "char_count": char_count,
                        "source_type": page_result.source_type,
                        "created_at": _now(),
                    }
                )

                total_chunks_stored += 1
                total_tokens_stored += token_count

        # Update progress after each page
        progress = round((page_result.page_number / max(total_pages, 1)) * 100, 1)
        async with session_factory() as session:
            await session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == job_id)
                .values(
                    processed_pages=page_result.page_number,
                    processed_chunks=total_chunks_stored,
                    processed_tokens=total_tokens_stored,
                    progress_percent=progress,
                )
            )
            await session.commit()

    # --- Persist chunk rows ---
    if chunk_rows:
        async with session_factory() as session:
            for row in chunk_rows:
                session.add(
                    DocumentChunk(
                        id=row["id"],
                        document_id=row["document_id"],
                        namespace_id=row["namespace_id"],
                        project_id=row["project_id"],
                        agent_id=row["agent_id"],
                        memory_id=row["memory_id"],
                        chunk_index=row["chunk_index"],
                        page_number=row["page_number"],
                        token_count=row["token_count"],
                        char_count=row["char_count"],
                        source_type=row["source_type"],
                        created_at=row["created_at"],
                    )
                )
            await session.commit()

    # --- Finalize document + job ---
    async with session_factory() as session:
        await session.execute(
            update(Document)
            .where(Document.id == doc_row.id)
            .values(
                status="completed",
                total_chunks=total_chunks_stored,
                total_tokens=total_tokens_stored,
                ocr_used=ocr_used,
            )
        )
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job_id)
            .values(
                status="completed",
                progress_percent=100.0,
                processed_chunks=total_chunks_stored,
                total_chunks=total_chunks_stored,
                processed_tokens=total_tokens_stored,
                finished_at=_now(),
            )
        )
        await session.commit()

    # Cleanup staging file
    try:
        staging_path.unlink(missing_ok=True)
        staging_path.parent.rmdir()
    except Exception:
        pass

    await vector_store.close()
    await engine.dispose()

    logger.info(
        "ingest.complete job_id=%s chunks=%d tokens=%d ocr=%s",
        job_id,
        total_chunks_stored,
        total_tokens_stored,
        ocr_used,
    )


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------


@celery_app.task(
    name="workers.tasks.document_ingest.run_document_ingest",
    bind=True,
    max_retries=3,
)
def run_document_ingest(self, job_id: str) -> None:
    """Celery entry-point: ingests a document identified by *job_id*."""
    try:
        asyncio.run(_run_ingest(job_id))
    except Exception as exc:
        logger.error("ingest.task_failed job_id=%s reason=%s", job_id, exc, exc_info=True)
        error_message = str(exc)[:1000]

        # Attempt to mark job as failed in DB
        async def _mark_failed() -> None:
            engine = _make_engine()
            session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
            async with session_factory() as session:
                job_row = await session.get(IngestionJob, job_id)
                if job_row:
                    await session.execute(
                        update(IngestionJob)
                        .where(IngestionJob.id == job_id)
                        .values(
                            status="failed",
                            finished_at=_now(),
                            error_message=error_message,
                        )
                    )
                    doc_row = await session.get(Document, job_row.document_id)
                    if doc_row:
                        await session.execute(
                            update(Document)
                            .where(Document.id == doc_row.id)
                            .values(status="failed", error_message=error_message)
                        )
                await session.commit()
            await engine.dispose()

        try:
            asyncio.run(_mark_failed())
        except Exception:
            pass

        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1))
