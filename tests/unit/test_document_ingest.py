from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from api.db.postgres import Base, Document, IngestionJob
from workers.tasks import document_ingest


@pytest.mark.asyncio
async def test_ingest_marks_job_and_document_failed_when_staging_file_missing(
    monkeypatch, tmp_path
):
    pytest.importorskip("aiosqlite")

    db_path = tmp_path / "ingest.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        doc = Document(
            id="doc-1",
            namespace_id="ns-test",
            project_id="proj-1",
            agent_id="agent-1",
            filename="missing.txt",
            mime_type="text/plain",
            size_bytes=42,
            sha256="sha-missing",
            status="queued",
            total_chunks=0,
            total_tokens=0,
            ocr_used=False,
            created_at=now,
            updated_at=now,
        )
        job = IngestionJob(
            id="job-1",
            document_id="doc-1",
            namespace_id="ns-test",
            status="queued",
            progress_percent=0.0,
            processed_pages=0,
            total_pages=0,
            processed_chunks=0,
            total_chunks=0,
            processed_tokens=0,
            created_at=now,
        )
        session.add_all([doc, job])
        await session.commit()

    monkeypatch.setattr(document_ingest, "_make_engine", lambda: engine)
    monkeypatch.setattr(document_ingest.settings, "UPLOAD_STAGING_DIR", str(tmp_path / "uploads"))

    await document_ingest._run_ingest("job-1")

    async with session_factory() as session:
        job_row = await session.get(IngestionJob, "job-1")
        doc_row = await session.get(Document, "doc-1")
        assert job_row is not None
        assert doc_row is not None
        assert job_row.status == "failed"
        assert doc_row.status == "failed"
        assert "Staging file not found" in (job_row.error_message or "")
        assert "Staging file not found" in (doc_row.error_message or "")

    await engine.dispose()
