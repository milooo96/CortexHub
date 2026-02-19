from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="session")
def run_real_integration() -> bool:
    return os.getenv("RUN_INTEGRATION", "0") == "1"


@pytest.fixture(scope="session")
def docker_services(run_real_integration):
    if not run_real_integration:
        return None
    # Placeholder hook for pytest-docker or external compose orchestration.
    # CI pipelines should ensure services are up before tests execute.
    return {
        "postgres": "localhost:5432",
        "redis": "localhost:6379",
        "qdrant": "localhost:6333",
        "neo4j": "localhost:7687",
    }
