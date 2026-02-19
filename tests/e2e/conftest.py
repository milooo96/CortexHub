from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="session")
def e2e_enabled() -> bool:
    return os.getenv("RUN_E2E", "0") == "1"


@pytest.fixture(scope="session")
def e2e_base_url() -> str:
    return os.getenv("E2E_BASE_URL", "http://localhost:8000")


@pytest.fixture(scope="session")
def e2e_api_key() -> str:
    return os.getenv("E2E_API_KEY", "")


@pytest.fixture
def require_e2e(e2e_enabled):
    if not e2e_enabled:
        pytest.skip("E2E suite disabled. Set RUN_E2E=1 to enable.")


@pytest.fixture
async def e2e_project_id(require_e2e, e2e_base_url, e2e_api_key) -> str:
    import httpx

    project_name = "e2e-project"
    headers = {"Authorization": f"Bearer {e2e_api_key}"} if e2e_api_key else {}

    async with httpx.AsyncClient(base_url=e2e_base_url, timeout=30) as client:
        create = await client.post(
            "/v1/projects",
            headers=headers,
            json={"name": project_name},
        )
        if create.status_code == 201:
            return create.json()["id"]

        # Project may already exist from a previous test run.
        if create.status_code == 409:
            listing = await client.get("/v1/projects", headers=headers, params={"limit": 200})
            assert listing.status_code == 200
            for item in listing.json().get("items", []):
                if item.get("name") == project_name:
                    return item["id"]

        pytest.fail(
            f"Unable to ensure e2e project. create_status={create.status_code} "
            f"body={create.text[:400]}"
        )
