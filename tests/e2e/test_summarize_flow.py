import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_summarize_flow(require_e2e, e2e_base_url, e2e_api_key, e2e_project_id):
    import httpx

    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}
    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        memory_ids = []
        for idx in range(3):
            store = await client.post(
                "/v1/memory/store",
                headers=headers,
                json={
                    "text": f"summarize item {idx}",
                    "agent_id": "e2e-agent",
                    "project_id": e2e_project_id,
                },
            )
            assert store.status_code == 201
            memory_ids.append(store.json()["memory_id"])

        summary = await client.post(
            "/v1/summarize",
            headers=headers,
            json={"memory_ids": memory_ids, "agent_id": "e2e-agent", "level": "brief"},
        )
        assert summary.status_code == 200
        assert summary.json()["source_count"] == len(memory_ids)
