"""Health and readiness endpoints."""

from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from api.config import get_settings
from api.db.postgres import AsyncSessionLocal

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(request: Request) -> dict[str, Any]:
    """Liveness endpoint: only checks that API process is running."""
    settings = get_settings()
    return {
        "status": "ok",
        "version": settings.APP_VERSION,
        "service": "api",
    }


async def _dependency_status(request: Request) -> tuple[dict[str, str], float]:
    start = time.perf_counter()
    settings = get_settings()
    services: dict[str, str] = {}

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        services["postgres"] = "ok"
    except Exception:
        services["postgres"] = "error"

    try:
        vector_store = getattr(request.app.state, "vector_store", None)
        if vector_store is not None and await vector_store.ping():
            services["qdrant"] = "ok"
        else:
            qdrant_url = f"http://{settings.QDRANT_HOST}:6333/health"
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(qdrant_url)
            services["qdrant"] = "ok" if resp.status_code == 200 else "error"
    except Exception:
        services["qdrant"] = "error"

    try:
        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            await redis.ping()
            services["redis"] = "ok"
        else:
            services["redis"] = "error"
    except Exception:
        services["redis"] = "error"

    try:
        graph_store = getattr(request.app.state, "graph_store", None)
        if graph_store is not None and await graph_store.ping():
            services["neo4j"] = "ok"
        else:
            services["neo4j"] = "error"
    except Exception:
        services["neo4j"] = "error"

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    return services, elapsed_ms


@router.get("/ready")
async def readiness_check(request: Request):
    """Readiness endpoint: checks dependency health and criticality."""
    settings = get_settings()
    services, latency_ms = await _dependency_status(request)

    critical_failed = [name for name in ("postgres", "qdrant") if services.get(name) != "ok"]
    degraded = [name for name in ("redis", "neo4j") if services.get(name) != "ok"]

    payload = {
        "status": "ready" if not critical_failed else "not_ready",
        "version": settings.APP_VERSION,
        "services": services,
        "critical_failed": critical_failed,
        "degraded": degraded,
        "latency_ms": latency_ms,
    }

    if critical_failed:
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload)
    return payload
