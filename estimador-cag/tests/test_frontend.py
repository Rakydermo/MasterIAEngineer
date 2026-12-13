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
    is_out_of_scope_result,
    phase_rows,
    request_payload,
    result_caption,
    result_from_response,
    summary_text,
    value_from_label,
)
from tests.helpers import VALID_RESULT, make_payload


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
    body = {"result": VALID_RESULT, "prompt_version": "v2"}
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


def test_out_of_scope_result_is_detected_without_computing_totals() -> None:
    safe = {
        "summary": "Out of scope: descripción no relacionada con software",
        "total_duration_weeks": 0,
        "total_cost_eur": 0,
        "confidence_pct": 0,
        "phases": [],
    }

    assert is_out_of_scope_result(safe) is True
    assert is_out_of_scope_result({**safe, "confidence_pct": 10}) is False
    assert is_out_of_scope_result(VALID_RESULT) is False


def test_estimate_json_400_keeps_the_generic_detail(monkeypatch) -> None:
    detail = "La descripción no cumple las reglas de contenido del servicio"
    error = FakeResponse(status_code=400, body={"detail": detail})
    monkeypatch.setattr(client.httpx, "Client", lambda **_: FakeClient(error, []))

    with pytest.raises(ApiError) as raised:
        estimate_json(make_payload())

    assert raised.value.status_code == 400
    assert raised.value.detail == detail
    assert "ignore previous" not in raised.value.detail.lower()


def test_result_from_response_tolerates_a_missing_version() -> None:
    assert result_from_response({"result": VALID_RESULT}) == (VALID_RESULT, None)
    assert result_from_response({"result": VALID_RESULT, "prompt_version": "v2"}) == (
        VALID_RESULT,
        "v2",
    )
    assert result_from_response({"text": "## Estimación"}) == (None, None)


def test_phase_rows_use_only_returned_fields() -> None:
    rows = phase_rows(VALID_RESULT)

    assert rows == [
        {
            "Fase": "Design",
            "Semanas": 4,
            "Coste (EUR)": 4000,
            "Confianza (%)": 90,
        },
        {
            "Fase": "Build",
            "Semanas": 6,
            "Coste (EUR)": 8000,
            "Confianza (%)": 70,
        },
    ]


def test_phase_rows_are_empty_without_phases() -> None:
    assert phase_rows({"summary": "sin fases"}) == []


def test_summary_text_comes_from_the_result() -> None:
    assert summary_text(VALID_RESULT) == VALID_RESULT["summary"]
    assert summary_text({}) == ""
