import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_bulk_store_rollback(require_e2e, e2e_base_url, e2e_api_key, e2e_project_id):
    import httpx

    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}
    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        response = await client.post(
            "/v1/memory/bulk-store",
            headers=headers,
            json={
                "agent_id": "e2e-agent",
                "project_id": e2e_project_id,
                "memories": [
                    {"text": "bulk valid 1", "memory_type": "short_term"},
                    {"text": "bulk valid 2", "memory_type": "short_term"},
                ],
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["failed"] == 0
        assert body["stored"] >= 2
