import pytest

pytest.importorskip("fastapi")

from api.middleware.auth import _parse_structured_key
from api.routers.auth import _build_raw_key


def test_structured_key_round_trip():
    raw = _build_raw_key("abc", "secret")
    assert _parse_structured_key(raw) == ("abc", "secret")


def test_structured_key_parser_rejects_invalid_format():
    assert _parse_structured_key("bad-key") is None
