import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_namespace_isolation(require_e2e, e2e_base_url):
    import httpx

    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        key_a = (
            await client.post("/v1/auth/keys", json={"name": "ns-a", "namespace_id": "ns-a"})
        ).json()["key"]
        key_b = (
            await client.post("/v1/auth/keys", json={"name": "ns-b", "namespace_id": "ns-b"})
        ).json()["key"]

        await client.post(
            "/v1/memory/store",
            headers={"Authorization": f"Bearer {key_a}"},
            json={"text": "namespace a memory", "agent_id": "a", "project_id": "proj"},
        )

        query_b = await client.post(
            "/v1/memory/query",
            headers={"Authorization": f"Bearer {key_b}"},
            json={"query": "namespace a", "agent_id": "b", "project_id": "proj", "top_k": 5},
        )
        assert query_b.status_code == 200
        assert all("namespace a memory" not in item.get("text", "") for item in query_b.json().get("results", []))
