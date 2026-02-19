import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_memory_lifecycle(require_e2e, e2e_base_url, e2e_api_key, e2e_project_id):
    import httpx

    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}
    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        store = await client.post(
            "/v1/memory/store",
            headers=headers,
            json={"text": "e2e lifecycle", "agent_id": "e2e-agent", "project_id": e2e_project_id},
        )
        assert store.status_code == 201
        memory_id = store.json()["memory_id"]

        query = await client.post(
            "/v1/memory/query",
            headers=headers,
            json={
                "query": "lifecycle",
                "agent_id": "e2e-agent",
                "project_id": e2e_project_id,
                "top_k": 5,
            },
        )
        assert query.status_code == 200

        patch = await client.patch(
            f"/v1/memory/{memory_id}",
            headers=headers,
            json={"importance": 0.9},
        )
        assert patch.status_code == 200

        delete = await client.delete(f"/v1/memory/{memory_id}", headers=headers)
        assert delete.status_code == 200
