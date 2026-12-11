"""Tests for the form client and presentation helpers, without network."""

from __future__ import annotations

import pytest

from frontend import client
from frontend.client import ApiError, api_base_url, estimate_json
from frontend.presentation import (
    DETAIL_LEVELS,
    OUTPUT_FORMATS,
    PROJECT_TYPES,
    error_text,
    request_payload,
    result_caption,
    text_from_response,
    value_from_label,
)
from tests.helpers import make_payload


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = {"x-request-id": "rid-123"} if headers is None else headers
        self.body = body if body is not None else {}
        self.text = str(self.body)

    def json(self) -> dict:
        return self.body


class FakeClient:
    def __init__(self, response: FakeResponse, calls: list[tuple]) -> None:
        self.response = response
        self.calls = calls

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def post(self, url: str, json: dict) -> FakeResponse:
        self.calls.append(("POST", url, json))
        return self.response


def test_api_base_url_default_and_override(monkeypatch) -> None:
    monkeypatch.delenv(client.BASE_URL_ENV, raising=False)
    assert api_base_url() == client.DEFAULT_BASE_URL
    monkeypatch.setenv(client.BASE_URL_ENV, "http://localhost:9000/")
    assert api_base_url() == "http://localhost:9000"


def test_estimate_json_success_and_error(monkeypatch) -> None:
    body = {"text": "## Estimación", "prompt_version": "v1"}
    calls: list[tuple] = []
    payload = make_payload()
    monkeypatch.setattr(
        client.httpx,
        "Client",
        lambda **_: FakeClient(FakeResponse(body=body), calls),
    )

    result, request_id = estimate_json(payload, base_url="http://svc")

    assert result == body
    assert request_id == "rid-123"
    assert calls == [("POST", "http://svc/api/v1/estimate", payload)]

    error = FakeResponse(status_code=422, body={"detail": "Inválida"})
    monkeypatch.setattr(client.httpx, "Client", lambda **_: FakeClient(error, []))
    with pytest.raises(ApiError) as raised:
        estimate_json(payload)

    assert raised.value.status_code == 422
    assert raised.value.detail == "Inválida"
    assert raised.value.request_id == "rid-123"


def test_request_payload_has_exactly_the_four_fields() -> None:
    payload = request_payload(
        "Descripción suficientemente larga", "web_saas", "medium", "phases_table"
    )

    assert payload == {
        "description": "Descripción suficientemente larga",
        "project_type": "web_saas",
        "detail_level": "medium",
        "output_format": "phases_table",
    }


@pytest.mark.parametrize(
    "options, label, expected",
    [
        (PROJECT_TYPES, "SaaS web", "web_saas"),
        (DETAIL_LEVELS, "Detallado", "detailed"),
        (OUTPUT_FORMATS, "Tabla de fases", "phases_table"),
    ],
)
def test_value_from_label(options, label, expected) -> None:
    assert value_from_label(options, label) == expected


def test_result_caption_and_error_text() -> None:
    assert result_caption("v1") == "Versión del prompt: `v1`"
    assert result_caption(None) == "Versión del prompt no disponible"
    assert error_text("Fallo", "rid-9") == "Fallo (request_id: rid-9)"
    assert error_text("Fallo", None) == "Fallo (request_id: desconocido)"


def test_text_from_response_tolerates_a_missing_version() -> None:
    assert text_from_response({"text": "## Estimación"}) == ("## Estimación", None)
    assert text_from_response({"text": "x", "prompt_version": "v1"}) == ("x", "v1")
