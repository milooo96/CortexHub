import pytest

pytest.importorskip("fastapi")
pytest.importorskip("celery")

from api.routers import memory as memory_router


@pytest.mark.asyncio
async def test_audit_pagination_and_summarize_endpoint(async_client, monkeypatch):
    monkeypatch.setattr(memory_router.run_conflict_scan, "delay", lambda **kwargs: None)
    monkeypatch.setattr(memory_router.run_summarize, "delay", lambda *args: None)

    store_resp = await async_client.post(
        "/v1/memory/store",
        json={
            "text": "audit summarize seed",
            "agent_id": "a1",
            "project_id": "proj-1",
            "memory_type": "short_term",
        },
    )
    assert store_resp.status_code == 201
    memory_id = store_resp.json()["memory_id"]

    audit_resp = await async_client.get("/v1/audit-log", params={"limit": 1})
    assert audit_resp.status_code == 200
    page = audit_resp.json()
    assert len(page) == 1
    assert page[0]["action"] in {"memory.store", "memory.query", "memory.bulk_store"}

    summarize_resp = await async_client.post(
        "/v1/summarize",
        json={"memory_ids": [memory_id], "agent_id": "a1", "level": "brief"},
    )
    assert summarize_resp.status_code == 200
    body = summarize_resp.json()
    assert body["source_count"] == 1
    assert "summary:" in body["summary"]
