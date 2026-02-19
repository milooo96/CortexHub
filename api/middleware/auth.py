"""Authentication middleware for CortexHub API."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import bcrypt
from sqlalchemy import select, update
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from api.config import get_settings
from api.db.postgres import ApiKey, AsyncSessionLocal

logger = logging.getLogger(__name__)

EXCLUDED_PATHS: set[str] = {
    "/v1/health",
    "/v1/ready",
    "/docs",
    "/openapi.json",
    "/redoc",
}

EXCLUDED_POST_PATHS: set[str] = {
    "/v1/auth/keys",
}


def _build_error_response(status_code: int, code: str, message: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": {},
                "request_id": request_id,
            }
        },
    )


def _parse_structured_key(raw_key: str) -> tuple[str, str] | None:
    if not raw_key.startswith("chtx_"):
        return None

    parts = raw_key.split("_", 2)
    if len(parts) != 3:
        return None

    _, key_id, secret = parts
    if not key_id or not secret:
        return None

    return key_id, secret


def _is_expired(api_key: ApiKey) -> bool:
    return bool(api_key.expires_at and api_key.expires_at <= datetime.now(timezone.utc))


class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self._settings = get_settings()

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        path = request.url.path
        method = request.method.upper()
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id

        settings = self._settings

        if path in EXCLUDED_PATHS:
            request.state.namespace_id = "dev-namespace" if settings.DEV_MODE else "anonymous"
            return await call_next(request)

        if method == "POST" and path in EXCLUDED_POST_PATHS:
            request.state.namespace_id = "dev-namespace" if settings.DEV_MODE else "anonymous"
            return await call_next(request)

        if path.startswith("/web") or path.startswith("/app") or path == "/":
            request.state.namespace_id = "dev-namespace" if settings.DEV_MODE else "anonymous"
            return await call_next(request)

        if settings.DEV_MODE:
            request.state.namespace_id = "dev-namespace"
            return await call_next(request)

        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return _build_error_response(
                401,
                "UNAUTHORIZED",
                "Missing or malformed Authorization header. Expected: Bearer {api_key}",
                request_id,
            )

        raw_key = auth_header[len("Bearer ") :].strip()
        if not raw_key:
            return _build_error_response(401, "UNAUTHORIZED", "API key must not be empty.", request_id)

        async with AsyncSessionLocal() as session:
            matched_key: ApiKey | None = None
            key_bits = _parse_structured_key(raw_key)

            if key_bits is not None:
                key_id, raw_secret = key_bits
                candidate = (
                    await session.execute(
                        select(ApiKey).where(ApiKey.id == key_id, ApiKey.revoked_at.is_(None))
                    )
                ).scalar_one_or_none()
                if candidate is not None and not _is_expired(candidate):
                    stored_hash = candidate.key_hash.encode("utf-8")
                    if bcrypt.checkpw(raw_secret.encode("utf-8"), stored_hash):
                        matched_key = candidate

            if matched_key is None and settings.LEGACY_AUTH_ENABLED:
                logger.warning("legacy_auth_path_used path=%s", path)
                candidates = (
                    await session.execute(select(ApiKey).where(ApiKey.revoked_at.is_(None)))
                ).scalars().all()
                for candidate in candidates:
                    if _is_expired(candidate):
                        continue
                    try:
                        stored_hash = candidate.key_hash.encode("utf-8")
                        if bcrypt.checkpw(raw_key.encode("utf-8"), stored_hash):
                            matched_key = candidate
                            break
                    except Exception:
                        continue

            if matched_key is None:
                return _build_error_response(
                    401,
                    "UNAUTHORIZED",
                    "Invalid, expired, or revoked API key.",
                    request_id,
                )

            await session.execute(
                update(ApiKey)
                .where(ApiKey.id == matched_key.id)
                .values(last_used=datetime.now(timezone.utc))
            )
            await session.commit()
            request.state.namespace_id = matched_key.namespace_id

        return await call_next(request)
