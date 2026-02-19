"""
Token-bucket rate limiting middleware for CortexHub API.

Uses Redis INCR + EXPIRE to implement a sliding 1-second window.
Limits are applied per namespace_id. When the bucket overflows,
a 429 response is returned with appropriate rate-limit headers.
"""

from __future__ import annotations

import math
import time
from typing import Any

from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from api.config import get_settings

_BUCKET_TTL_SECONDS: int = 1  # Window duration.
_BUCKET_KEY_PREFIX: str = "cortex:ratelimit:"


def _build_429_response(
    limit: int,
    reset_ts: int,
    request_id: str,
) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "RATE_LIMITED",
            "message": "Too many requests. Please slow down.",
            "details": {},
            "request_id": request_id,
        }
    }
    response = JSONResponse(status_code=429, content=body)
    response.headers["X-RateLimit-Limit"] = str(limit)
    response.headers["X-RateLimit-Remaining"] = "0"
    response.headers["X-RateLimit-Reset"] = str(reset_ts)
    response.headers["Retry-After"] = "1"
    return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-namespace token bucket rate limiter backed by Redis."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self._settings = get_settings()
        self._redis: Redis | None = None

    def _get_redis(self, request: Request) -> Redis | None:
        """Retrieve the shared Redis connection from app state."""
        return getattr(request.app.state, "redis", None)

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        settings = self._settings
        limit: int = settings.RATE_LIMIT_BURST

        # Determine the namespace identifier (set by AuthMiddleware).
        namespace_id: str = getattr(request.state, "namespace_id", "anonymous")
        bucket_key: str = f"{_BUCKET_KEY_PREFIX}{namespace_id}"

        request_id: str = getattr(request.state, "request_id", str(int(time.time() * 1000)))
        reset_ts: int = math.ceil(time.time()) + _BUCKET_TTL_SECONDS

        redis: Redis | None = self._get_redis(request)

        if redis is not None:
            try:
                # Increment the counter atomically.
                count: int = await redis.incr(bucket_key)
                # Set expiry only on the first increment so the window is fixed.
                if count == 1:
                    await redis.expire(bucket_key, _BUCKET_TTL_SECONDS)

                remaining: int = max(0, limit - count)

                if count > limit:
                    return _build_429_response(limit, reset_ts, request_id)

            except Exception:
                # If Redis is unavailable, fail open (allow the request).
                count = 0
                remaining = limit
        else:
            # No Redis available — allow all requests.
            count = 0
            remaining = limit

        response: Response = await call_next(request)

        # Attach rate-limit headers to every successful response.
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_ts)

        return response
