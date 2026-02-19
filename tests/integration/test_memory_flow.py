import pytest

pytest.importorskip("fastapi")
pytest.importorskip("celery")

from api.routers import memory as memory_router


@pytest.mark.asyncio
async def test_store_then_query_memory_flow(async_client, monkeypatch):
    monkeypatch.setattr(memory_router.run_conflict_scan, "delay", lambda **kwargs: None)
    monkeypatch.setattr(memory_router.run_summarize, "delay", lambda *args: None)

    store_resp = await async_client.post(
        "/v1/memory/store",
        json={
            "text": "Cortex stores memory",
            "agent_id": "a1",
            "project_id": "proj-1",
            "memory_type": "short_term",
            "importance": 0.8,
            "tags": ["demo"],
            "metadata": {},
        },
    )
    assert store_resp.status_code == 201

    query_resp = await async_client.post(
        "/v1/memory/query",
        json={
            "query": "stores",
            "agent_id": "a1",
            "project_id": "proj-1",
            "top_k": 5,
            "summarize": True,
        },
    )
    assert query_resp.status_code == 200
    body = query_resp.json()
    assert len(body["results"]) == 1
    assert body["results"][0]["text"] == "Cortex stores memory"
    assert body["summary"].startswith("summary:")
