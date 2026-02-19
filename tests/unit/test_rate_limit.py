from api.middleware.rate_limit import _build_429_response


def test_429_response_has_rate_limit_headers():
    response = _build_429_response(limit=5, reset_ts=42, request_id="req-123")
    assert response.status_code == 429
    assert response.headers["X-RateLimit-Limit"] == "5"
    assert response.headers["X-RateLimit-Remaining"] == "0"
    assert response.headers["X-RateLimit-Reset"] == "42"
    assert response.headers["Retry-After"] == "1"
