import os

import pytest

pytest.importorskip("httpx")


@pytest.mark.asyncio
async def test_auth_key_lifecycle(require_e2e, e2e_base_url):
    import httpx

    namespace_id = "dev-namespace" if os.getenv("DEV_MODE", "false").lower() == "true" else "e2e-namespace"

    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        create = await client.post(
            "/v1/auth/keys",
            json={"name": "e2e-key", "namespace_id": namespace_id},
        )
        assert create.status_code == 201
        body = create.json()
        key = body.get("key")
        key_id = body["id"]

        list_resp = await client.get("/v1/auth/keys", headers={"Authorization": f"Bearer {key}"})
        assert list_resp.status_code == 200

        revoke = await client.delete(f"/v1/auth/keys/{key_id}", headers={"Authorization": f"Bearer {key}"})
        assert revoke.status_code == 200
