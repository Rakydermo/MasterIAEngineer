"""Minimal HTTP client used by the typed form UI."""

from __future__ import annotations

import os
from typing import Any

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_S = 300.0
BASE_URL_ENV = "UI_API_BASE_URL"
TIMEOUT_ENV = "UI_TIMEOUT_S"


def api_base_url() -> str:
    """Return the configured service URL, without a trailing slash."""
    return os.getenv(BASE_URL_ENV, DEFAULT_BASE_URL).rstrip("/")


def client_timeout_s() -> float:
    """Return the read timeout, wide enough for a full estimation response."""
    return float(os.getenv(TIMEOUT_ENV, str(DEFAULT_TIMEOUT_S)))


class ApiError(Exception):
    """A service error returned before a response was available."""

    def __init__(self, detail: str, status_code: int, request_id: str | None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.request_id = request_id


def _error_detail(response: httpx.Response) -> str:
    """Read the stable detail from an HTTP error body."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return str(detail) if detail else response.text or "Error del servicio"


def estimate_json(
    payload: dict[str, Any],
    base_url: str | None = None,
    timeout_s: float | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Call the JSON endpoint and return its body and request id."""
    url = base_url or api_base_url()
    timeout = timeout_s if timeout_s is not None else client_timeout_s()
    with httpx.Client(timeout=timeout) as client:
        response = client.post(f"{url}/api/v1/estimate", json=payload)
    request_id = response.headers.get("x-request-id")
    if response.status_code >= 400:
        raise ApiError(_error_detail(response), response.status_code, request_id)
    return response.json(), request_id
