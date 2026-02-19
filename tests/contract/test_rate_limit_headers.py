import pytest

pytest.importorskip("fastapi")

from httpx import ASGITransport, AsyncClient

from api.config import settings
from api.main import create_app


class _RedisCounter:
    def __init__(self):
        self.counters: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def expire(self, key: str, ttl: int) -> None:
        return None


@pytest.mark.asyncio
async def test_rate_limit_headers(monkeypatch):
    monkeypatch.setattr(settings, "DEV_MODE", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_BURST", 1)

    app = create_app()
    app.state.redis = _RedisCounter()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.get("/v1/health")
        assert first.status_code == 200

        second = await client.get("/v1/health")
        assert second.status_code == 429

    assert second.headers["X-RateLimit-Limit"] == "1"
    assert second.headers["X-RateLimit-Remaining"] == "0"
    assert "X-RateLimit-Reset" in second.headers
    assert second.headers["Retry-After"] == "1"
