"""UI flows driven through Streamlit's AppTest, without network or real keys."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")

from streamlit.testing.v1 import AppTest  # noqa: E402

from frontend import client as client_module  # noqa: E402
from frontend.presentation import (  # noqa: E402
    DETAIL_LEVELS,
    OUTPUT_FORMATS,
    PROJECT_TYPES,
)
from tests.helpers import DESCRIPTION, VALID_RESULT  # noqa: E402

APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.body = body if body is not None else {}
        self.headers = headers or {"x-request-id": "rid-ui"}
        self.text = str(self.body)

    def json(self) -> dict:
        return self.body


class FakeClient:
    def __init__(self, calls: list[tuple], body: dict, status_code: int = 200) -> None:
        self.calls = calls
        self.body = body
        self.status_code = status_code

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def post(self, url: str, json: dict) -> FakeResponse:
        self.calls.append(("POST", url, json))
        return FakeResponse(status_code=self.status_code, body=self.body)


def _body() -> dict:
    return {"result": VALID_RESULT, "prompt_version": "v2"}


def _make_app(monkeypatch, *, base_url: str, body: dict | None = None, status_code: int = 200):
    calls: list[tuple] = []

    def _factory(**kwargs):
        return FakeClient(calls, body if body is not None else _body(), status_code)

    monkeypatch.setattr(client_module.httpx, "Client", _factory)
    monkeypatch.setenv("UI_API_BASE_URL", base_url)
    return AppTest.from_file(APP_PATH, default_timeout=20).run(), calls


def _fill_form(at, description: str = DESCRIPTION, output_label: str | None = None) -> None:
    at.text_area[0].set_value(description)
    at.selectbox[0].set_value(PROJECT_TYPES[1][1])
    at.selectbox[1].set_value(DETAIL_LEVELS[1][1])
    at.selectbox[2].set_value(output_label or OUTPUT_FORMATS[0][1])


def test_form_sends_typed_payload_and_shows_version(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-1")

    _fill_form(at)
    at.button[0].click().run()

    assert not at.exception
    assert calls == [
        (
            "POST",
            "http://ui-1/api/v1/estimate",
            {
                "description": DESCRIPTION,
                "project_type": "web_saas",
                "detail_level": "medium",
                "output_format": "phases_table",
            },
        )
    ]
    assert len(at.dataframe) == 1
    assert at.dataframe[0].value.to_dict("records") == [
        {"Fase": "Design", "Semanas": 4, "Coste (EUR)": 4000, "Confianza (%)": 90},
        {"Fase": "Build", "Semanas": 6, "Coste (EUR)": 8000, "Confianza (%)": 70},
    ]
    assert not any(item.value == VALID_RESULT["summary"] for item in at.markdown)
    assert any("Versión del prompt" in item.value for item in at.caption)


def test_rerun_does_not_resend(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-2")

    _fill_form(at)
    at.button[0].click().run()
    at.selectbox[1].set_value(DETAIL_LEVELS[2][1]).run()

    assert len(calls) == 1


def test_validation_error_is_visible_without_estimation(monkeypatch) -> None:
    at, calls = _make_app(
        monkeypatch,
        base_url="http://ui-3",
        body={"detail": "Descripción demasiado corta"},
        status_code=422,
    )

    _fill_form(at)
    at.button[0].click().run()

    assert any("Descripción demasiado corta" in item.value for item in at.error)
    assert not at.dataframe
    assert not any(item.value == VALID_RESULT["summary"] for item in at.markdown)
    assert len(calls) == 1


def test_response_without_version_shows_unavailable(monkeypatch) -> None:
    at, _ = _make_app(monkeypatch, base_url="http://ui-4", body={"result": VALID_RESULT})

    _fill_form(at)
    at.button[0].click().run()

    assert len(at.dataframe) == 1
    assert any("no disponible" in item.value for item in at.caption)


def test_narrative_shows_summary_without_table(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-6")

    _fill_form(at, output_label=OUTPUT_FORMATS[2][1])
    at.button[0].click().run()

    assert calls[0][2]["output_format"] == "narrative"
    assert any(item.value == VALID_RESULT["summary"] for item in at.markdown)
    assert not at.dataframe


def test_phases_table_without_phases_shows_summary_and_notice(monkeypatch) -> None:
    result = {**VALID_RESULT, "phases": []}
    at, _ = _make_app(
        monkeypatch,
        base_url="http://ui-7",
        body={"result": result, "prompt_version": "v2"},
    )

    _fill_form(at)
    at.button[0].click().run()

    assert not at.dataframe
    assert any(item.value == VALID_RESULT["summary"] for item in at.markdown)
    assert any("no incluye fases" in item.value for item in at.caption)


def test_response_without_result_warns_instead_of_showing_estimation(monkeypatch) -> None:
    at, _ = _make_app(monkeypatch, base_url="http://ui-8", body={"prompt_version": "v2"})

    _fill_form(at)
    at.button[0].click().run()

    assert any("sin estimación" in item.value for item in at.warning)
    assert not at.dataframe
    assert not any(item.value == VALID_RESULT["summary"] for item in at.markdown)


def test_successive_submissions_are_independent(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-5")

    _fill_form(at)
    at.button[0].click().run()
    at.button[0].click().run()

    assert len(calls) == 2
    assert calls[0][2] == calls[1][2]
