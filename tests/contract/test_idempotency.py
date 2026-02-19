import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from api.middleware.idempotency import IdempotencyMiddleware


class _RedisMemory:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = value


@pytest.mark.asyncio
async def test_idempotency_replay_returns_cached_response():
    app = FastAPI()
    app.state.redis = _RedisMemory()
    app.add_middleware(IdempotencyMiddleware)

    state = {"count": 0}

    @app.post("/write")
    async def _write(payload: dict):
        state["count"] += 1
        return {"count": state["count"], "payload": payload}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        headers = {"Idempotency-Key": "abc-123"}
        first = await client.post("/write", json={"x": 1}, headers=headers)
        second = await client.post("/write", json={"x": 1}, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert state["count"] == 1
    assert second.headers["X-Idempotent-Replay"] == "true"
