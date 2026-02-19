import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_graph_traversal(require_e2e, e2e_base_url, e2e_api_key, e2e_project_id):
    import httpx

    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}
    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        update = await client.post(
            "/v1/graph/update",
            headers=headers,
            json={
                "agent_id": "e2e-agent",
                "project_id": e2e_project_id,
                "entities": [{"entity_id": "e2e-node", "name": "Node", "entity_type": "Concept"}],
                "relations": [],
            },
        )
        assert update.status_code == 200

        traverse = await client.get(
            "/v1/graph/traverse",
            headers=headers,
            params={"node_id": "e2e-node", "depth": 2},
        )
        assert traverse.status_code in (200, 404)
