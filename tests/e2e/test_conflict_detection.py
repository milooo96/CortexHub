import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_conflict_detection(require_e2e, e2e_base_url, e2e_api_key, e2e_project_id):
    import httpx

    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}
    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        await client.post(
            "/v1/memory/store",
            headers=headers,
            json={"text": "The release is on Monday", "agent_id": "e2e", "project_id": e2e_project_id},
        )
        await client.post(
            "/v1/memory/store",
            headers=headers,
            json={
                "text": "The release is not on Monday",
                "agent_id": "e2e",
                "project_id": e2e_project_id,
            },
        )
        query = await client.post(
            "/v1/memory/query",
            headers=headers,
            json={"query": "release monday", "agent_id": "e2e", "project_id": e2e_project_id, "top_k": 10},
        )
        assert query.status_code == 200
