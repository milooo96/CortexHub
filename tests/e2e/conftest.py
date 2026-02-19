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
