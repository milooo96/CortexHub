"""Redis-backed distributed locking helpers for workers."""

from __future__ import annotations

import uuid

from redis.asyncio import Redis


async def acquire_lock(redis: Redis, key: str, ttl_seconds: int) -> str | None:
    token = str(uuid.uuid4())
    acquired = await redis.set(key, token, nx=True, ex=ttl_seconds)
    if acquired:
        return token
    return None


async def release_lock(redis: Redis, key: str, token: str) -> None:
    value = await redis.get(key)
    if value == token:
        await redis.delete(key)
