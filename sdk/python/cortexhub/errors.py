from __future__ import annotations

from typing import Any


class CortexHubError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details or {}


class AuthenticationError(CortexHubError):
    pass


class RateLimitError(CortexHubError):
    pass


class ValidationError(CortexHubError):
    pass


class NotFoundError(CortexHubError):
    pass


class ServerError(CortexHubError):
    pass


def raise_for_error(status_code: int, payload: dict[str, Any]) -> None:
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    message = error.get("message") or f"Request failed with status {status_code}"
    details = error.get("details") or {}

    if status_code in (401, 403):
        raise AuthenticationError(message, status_code=status_code, details=details)
    if status_code == 404:
        raise NotFoundError(message, status_code=status_code, details=details)
    if status_code == 422:
        raise ValidationError(message, status_code=status_code, details=details)
    if status_code == 429:
        raise RateLimitError(message, status_code=status_code, details=details)
    if status_code >= 500:
        raise ServerError(message, status_code=status_code, details=details)

    raise CortexHubError(message, status_code=status_code, details=details)
