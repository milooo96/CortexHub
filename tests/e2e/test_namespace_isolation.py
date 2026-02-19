import os

import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_namespace_isolation(require_e2e, e2e_base_url):
    import httpx

    if os.getenv("DEV_MODE", "false").lower() == "true":
        pytest.skip("Namespace isolation e2e requires DEV_MODE=false.")

    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        key_a = (
            await client.post("/v1/auth/keys", json={"name": "ns-a", "namespace_id": "ns-a"})
        ).json()["key"]
        key_b = (
            await client.post("/v1/auth/keys", json={"name": "ns-b", "namespace_id": "ns-b"})
        ).json()["key"]

        project_a = await client.post(
            "/v1/projects",
            headers={"Authorization": f"Bearer {key_a}"},
            json={"name": "proj"},
        )
        assert project_a.status_code in (201, 409)
        if project_a.status_code == 201:
            project_a_id = project_a.json()["id"]
        else:
            list_a = await client.get(
                "/v1/projects",
                headers={"Authorization": f"Bearer {key_a}"},
                params={"limit": 200},
            )
            assert list_a.status_code == 200
            project_a_id = next(
                item["id"] for item in list_a.json().get("items", []) if item.get("name") == "proj"
            )

        project_b = await client.post(
            "/v1/projects",
            headers={"Authorization": f"Bearer {key_b}"},
            json={"name": "proj"},
        )
        assert project_b.status_code in (201, 409)
        if project_b.status_code == 201:
            project_b_id = project_b.json()["id"]
        else:
            list_b = await client.get(
                "/v1/projects",
                headers={"Authorization": f"Bearer {key_b}"},
                params={"limit": 200},
            )
            assert list_b.status_code == 200
            project_b_id = next(
                item["id"] for item in list_b.json().get("items", []) if item.get("name") == "proj"
            )

        await client.post(
            "/v1/memory/store",
            headers={"Authorization": f"Bearer {key_a}"},
            json={"text": "namespace a memory", "agent_id": "a", "project_id": project_a_id},
        )

        query_b = await client.post(
            "/v1/memory/query",
            headers={"Authorization": f"Bearer {key_b}"},
            json={"query": "namespace a", "agent_id": "b", "project_id": project_b_id, "top_k": 5},
        )
        assert query_b.status_code == 200
        assert all("namespace a memory" not in item.get("text", "") for item in query_b.json().get("results", []))
