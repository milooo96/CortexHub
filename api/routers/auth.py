"""Authentication key management endpoints."""

from __future__ import annotations

import secrets
import string
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select

from api.config import settings
from api.db.postgres import ApiKey, Namespace, get_db
from api.dependencies import get_namespace_id
from api.models import ApiKeyCreateRequest, ApiKeyResponse, PaginatedResponse

router = APIRouter(tags=["auth"])

_API_KEY_PREFIX = "chtx"
_API_KEY_BODY = string.ascii_letters + string.digits
_API_KEY_LENGTH = 48


def _to_response(api_key: ApiKey, raw_key: str | None = None) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=api_key.id,
        namespace_id=api_key.namespace_id,
        name=api_key.name,
        key=raw_key,
        scopes=api_key.scopes,
        created_at=api_key.created_at.isoformat(),
        last_used=api_key.last_used.isoformat() if api_key.last_used else None,
        revoked_at=api_key.revoked_at.isoformat() if api_key.revoked_at else None,
        expires_at=api_key.expires_at.isoformat() if api_key.expires_at else None,
    )


def _build_raw_key(key_id: str, secret: str) -> str:
    return f"{_API_KEY_PREFIX}_{key_id}_{secret}"


def _generate_secret() -> str:
    return "".join(secrets.choice(_API_KEY_BODY) for _ in range(_API_KEY_LENGTH))


def _parse_cursor(cursor: str | None) -> datetime | None:
    if not cursor:
        return None
    try:
        parsed = datetime.fromisoformat(cursor)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid cursor format.") from exc


@router.post("/auth/keys", response_model=ApiKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: ApiKeyCreateRequest,
    db=Depends(get_db),
) -> ApiKeyResponse:
    namespace_id = body.namespace_id or ("dev-namespace" if settings.DEV_MODE else None)
    if namespace_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="namespace_id is required when DEV_MODE is disabled.",
        )

    existing = await db.execute(select(Namespace).where(Namespace.id == namespace_id))
    namespace = existing.scalar_one_or_none()
    if namespace is None:
        namespace = Namespace(id=namespace_id, name=namespace_id)
        db.add(namespace)
        await db.flush()

    key_id = str(uuid.uuid4())
    raw_secret = _generate_secret()
    raw_key = _build_raw_key(key_id, raw_secret)
    hashed_secret = bcrypt.hashpw(raw_secret.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    expires_at = None
    if body.expires_in_days:
        expires_at = datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)

    api_key = ApiKey(
        id=key_id,
        namespace_id=namespace_id,
        key_hash=hashed_secret,
        name=body.name,
        scopes=body.scopes,
        expires_at=expires_at,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)

    return _to_response(api_key, raw_key=raw_key)


@router.get(
    "/auth/keys",
    response_model=PaginatedResponse[ApiKeyResponse],
    status_code=status.HTTP_200_OK,
)
async def list_api_keys(
    namespace_id: str = Depends(get_namespace_id),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, description="ISO timestamp cursor"),
    db=Depends(get_db),
) -> PaginatedResponse[ApiKeyResponse]:
    created_before = _parse_cursor(cursor)

    stmt = select(ApiKey).where(ApiKey.namespace_id == namespace_id)
    if created_before is not None:
        stmt = stmt.where(ApiKey.created_at < created_before)

    stmt = stmt.order_by(ApiKey.created_at.desc()).limit(limit + 1)
    result = await db.execute(stmt)
    rows = result.scalars().all()

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = rows[-1].created_at.isoformat() if has_more and rows else None

    total_stmt = select(func.count()).select_from(ApiKey).where(ApiKey.namespace_id == namespace_id)
    total = int((await db.execute(total_stmt)).scalar_one())

    return PaginatedResponse(
        items=[_to_response(row) for row in rows],
        total=total,
        cursor=next_cursor,
    )


@router.delete("/auth/keys/{key_id}", response_model=ApiKeyResponse, status_code=status.HTTP_200_OK)
async def revoke_api_key(
    key_id: str,
    namespace_id: str = Depends(get_namespace_id),
    db=Depends(get_db),
) -> ApiKeyResponse:
    stmt = select(ApiKey).where(ApiKey.id == key_id, ApiKey.namespace_id == namespace_id)
    result = await db.execute(stmt)
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")

    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(api_key)

    return _to_response(api_key)
