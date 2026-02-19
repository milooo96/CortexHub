from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from api.db.postgres import Document, DocumentChunk, IngestionJob
from api.dependencies import get_namespace_id, get_vector_store
from api.routers import brain as brain_router


@pytest.fixture
def brain_app(async_db_session, dummy_vector_store):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI

    from api.db.postgres import get_db

    _, override_db = async_db_session

    app = FastAPI()
    app.include_router(brain_router.router, prefix="/v1")

    async def override_namespace_id() -> str:
        return "ns-test"

    app.dependency_overrides[get_namespace_id] = override_namespace_id
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_vector_store] = lambda: dummy_vector_store
    return app


@pytest.fixture
async def brain_client(brain_app):
    pytest.importorskip("fastapi")
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=brain_app), base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_upload_success_creates_document_and_job(
    brain_client, async_db_session, monkeypatch, tmp_path
):
    monkeypatch.setattr(brain_router.settings, "UPLOAD_STAGING_DIR", str(tmp_path))
    dispatched: list[str] = []
    monkeypatch.setattr(
        brain_router.run_document_ingest,
        "delay",
        lambda job_id: dispatched.append(job_id),
        raising=False,
    )

    response = await brain_client.post(
        "/v1/brain/upload",
        files={"file": ("notes.txt", b"hello cortexhub", "text/plain")},
        data={"project_id": "proj-1", "agent_id": "agent-1"},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "queued"
    assert len(dispatched) == 1
    assert payload["job_id"] == dispatched[0]

    session_factory, _ = async_db_session
    async with session_factory() as session:
        doc = await session.get(Document, payload["document_id"])
        job = await session.get(IngestionJob, payload["job_id"])
        assert doc is not None
        assert doc.namespace_id == "ns-test"
        assert doc.project_id == "proj-1"
        assert doc.status == "queued"
        assert job is not None
        assert job.document_id == doc.id
        assert Path(tmp_path, payload["job_id"], "notes.txt").exists()


@pytest.mark.asyncio
async def test_upload_duplicate_returns_409(brain_client, monkeypatch, tmp_path):
    monkeypatch.setattr(brain_router.settings, "UPLOAD_STAGING_DIR", str(tmp_path))
    monkeypatch.setattr(brain_router.run_document_ingest, "delay", lambda _: None, raising=False)

    files = {"file": ("dup.txt", b"same-content", "text/plain")}
    data = {"project_id": "proj-1"}
    first = await brain_client.post("/v1/brain/upload", files=files, data=data)
    second = await brain_client.post("/v1/brain/upload", files=files, data=data)

    assert first.status_code == 201
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["document_id"] == first.json()["document_id"]
    assert detail["job_id"] == first.json()["job_id"]


@pytest.mark.asyncio
async def test_brain_stats_and_proof_are_namespace_scoped(brain_client, async_db_session):
    session_factory, _ = async_db_session
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        doc_1 = Document(
            id="doc-1",
            namespace_id="ns-test",
            project_id="proj-1",
            filename="a.txt",
            mime_type="text/plain",
            size_bytes=100,
            sha256="sha-a",
            status="completed",
            total_chunks=2,
            total_tokens=50,
            ocr_used=False,
            created_at=now,
            updated_at=now,
        )
        doc_2 = Document(
            id="doc-2",
            namespace_id="other-ns",
            project_id="proj-1",
            filename="b.txt",
            mime_type="text/plain",
            size_bytes=200,
            sha256="sha-b",
            status="completed",
            total_chunks=3,
            total_tokens=70,
            ocr_used=False,
            created_at=now,
            updated_at=now,
        )
        session.add_all([doc_1, doc_2])
        session.add_all(
            [
                DocumentChunk(
                    id="chunk-1",
                    document_id="doc-1",
                    namespace_id="ns-test",
                    project_id="proj-1",
                    agent_id="agent",
                    memory_id="m-1",
                    chunk_index=0,
                    page_number=1,
                    token_count=25,
                    char_count=100,
                    source_type="text",
                    created_at=now,
                ),
                DocumentChunk(
                    id="chunk-2",
                    document_id="doc-1",
                    namespace_id="ns-test",
                    project_id="proj-1",
                    agent_id="agent",
                    memory_id="m-2",
                    chunk_index=1,
                    page_number=1,
                    token_count=25,
                    char_count=100,
                    source_type="pdf_text",
                    created_at=now,
                ),
                DocumentChunk(
                    id="chunk-3",
                    document_id="doc-2",
                    namespace_id="other-ns",
                    project_id="proj-1",
                    agent_id="agent",
                    memory_id="m-3",
                    chunk_index=0,
                    page_number=1,
                    token_count=70,
                    char_count=140,
                    source_type="pdf_ocr",
                    created_at=now,
                ),
            ]
        )
        await session.commit()

    stats_resp = await brain_client.get("/v1/brain/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_documents"] == 1
    assert stats["total_chunks"] == 2
    assert stats["total_tokens_exact"] == 50
    assert stats["source_breakdown"]["text"] == 1
    assert stats["source_breakdown"]["pdf_text"] == 1
    assert stats["source_breakdown"]["pdf_ocr"] == 0

    proof_resp = await brain_client.post(
        "/v1/brain/proof/generate",
        json={"project_id": "proj-1", "target_tokens": 10},
    )
    assert proof_resp.status_code == 200
    proof = proof_resp.json()
    assert proof["document_count"] == 1
    assert proof["chunk_count"] == 2
    assert proof["total_tokens_exact"] == 50
    assert proof["meets_target"] is True
    assert len(proof["report_hash_sha256"]) == 64
    assert proof["top_documents"][0]["document_id"] == "doc-1"


@pytest.mark.asyncio
async def test_document_and_job_namespace_isolation(brain_client, async_db_session):
    session_factory, _ = async_db_session
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        doc = Document(
            id="doc-other",
            namespace_id="other-ns",
            project_id="proj-1",
            filename="hidden.txt",
            mime_type="text/plain",
            size_bytes=10,
            sha256="sha-other",
            status="queued",
            total_chunks=0,
            total_tokens=0,
            ocr_used=False,
            created_at=now,
            updated_at=now,
        )
        job = IngestionJob(
            id="job-other",
            document_id="doc-other",
            namespace_id="other-ns",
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

    assert (await brain_client.get("/v1/brain/documents/doc-other")).status_code == 404
    assert (await brain_client.get("/v1/brain/jobs/job-other")).status_code == 404


@pytest.mark.asyncio
async def test_invalid_proof_payload_returns_422(brain_client):
    response = await brain_client.post("/v1/brain/proof/generate", json={"target_tokens": 0})
    assert response.status_code == 422
