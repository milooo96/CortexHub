"""Idempotency middleware for POST endpoints."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

_IDEMPOTENCY_TTL_SECONDS = 24 * 60 * 60
_IDEMPOTENCY_PREFIX = "cortex:idempotency"


class IdempotencyMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next):
        if request.method.upper() != "POST":
            return await call_next(request)

        header_key = request.headers.get("Idempotency-Key")
        if not header_key:
            return await call_next(request)

        redis: Redis | None = getattr(request.app.state, "redis", None)
        if redis is None:
            return await call_next(request)

        body = await request.body()
        namespace_id = getattr(request.state, "namespace_id", "anonymous")
        body_hash = hashlib.sha256(body).hexdigest()
        cache_key = (
            f"{_IDEMPOTENCY_PREFIX}:{namespace_id}:{request.method}:{request.url.path}:"
            f"{body_hash}:{header_key}"
        )

        cached = await redis.get(cache_key)
        if cached:
            payload = json.loads(cached)
            return Response(
                content=payload.get("body", "").encode("utf-8"),
                status_code=int(payload.get("status", 200)),
                media_type=payload.get("media_type", "application/json"),
                headers={"X-Idempotent-Replay": "true"},
            )

        response = await call_next(request)
        response_body = b""
        async for chunk in response.body_iterator:
            response_body += chunk

        replay_payload: dict[str, Any] = {
            "status": response.status_code,
            "body": response_body.decode("utf-8", errors="replace"),
            "media_type": response.media_type or "application/json",
        }
        if response.status_code < 500:
            await redis.set(cache_key, json.dumps(replay_payload), ex=_IDEMPOTENCY_TTL_SECONDS)

        headers = dict(response.headers)
        headers["X-Idempotent-Replay"] = "false"
        return Response(
            content=response_body,
            status_code=response.status_code,
            media_type=response.media_type,
            headers=headers,
        )
