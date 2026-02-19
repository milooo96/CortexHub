import pytest

pytest.importorskip("fastapi")

from httpx import ASGITransport, AsyncClient

from api.config import settings
from api.main import create_app


def _assert_error_shape(payload: dict):
    assert "error" in payload
    error = payload["error"]
    assert "code" in error
    assert "message" in error
    assert "details" in error
    assert "request_id" in error


@pytest.mark.asyncio
async def test_error_envelope_for_401(monkeypatch):
    monkeypatch.setattr(settings, "DEV_MODE", False)
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/v1/projects")

    assert response.status_code == 401
    _assert_error_shape(response.json())


@pytest.mark.asyncio
async def test_error_envelope_for_404_422_500(monkeypatch):
    monkeypatch.setattr(settings, "DEV_MODE", True)
    app = create_app()

    @app.get("/v1/boom")
    async def _boom():
        raise RuntimeError("boom")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        not_found = await client.get("/v1/does-not-exist")
        assert not_found.status_code == 404
        _assert_error_shape(not_found.json())

        validation = await client.post("/v1/auth/keys", json={})
        assert validation.status_code == 422
        _assert_error_shape(validation.json())

        server_error = await client.get("/v1/boom")
        assert server_error.status_code == 500
        _assert_error_shape(server_error.json())
