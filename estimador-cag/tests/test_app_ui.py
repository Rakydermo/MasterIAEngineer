"""UI flows driven through Streamlit's AppTest, without network or real keys."""

import json
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")

from streamlit.testing.v1 import AppTest  # noqa: E402

from frontend import client as client_module  # noqa: E402
from frontend.presentation import (  # noqa: E402
    cache_entries,
    local_entry_id,
    replay_badge,
    title_from_estimation,
)

APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")
TEXT = "x" * 60
DONE = json.dumps(
    {
        "model": "claude-haiku-4-5",
        "provider": "anthropic",
        "usage": {
            "input_tokens": 3,
            "output_tokens": 5,
            "total_tokens": 8,
            "cost_usd": 0.0001,
        },
        "cache_hit": False,
        "duration_ms": 12.5,
    }
)
SSE_LINES = [
    "event: meta",
    'data: {"cache_hit": false}',
    "",
    "event: delta",
    "data: ## Estimación",
    "",
    "event: done",
    "data: " + DONE,
    "",
]
ERROR_LINES = [
    "event: meta",
    'data: {"cache_hit": false}',
    "",
    "event: delta",
    "data: texto parcial",
    "",
    "event: error",
    'data: {"code": "upstream", "detail": "No disponible", "request_id": "rid"}',
    "",
]


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        lines: list[str] | None = None,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.lines = lines or []
        self.body = body if body is not None else {}
        self.headers = headers or {"x-request-id": "rid-ui"}
        self.text = json.dumps(self.body)

    def json(self) -> dict:
        return self.body

    def iter_lines(self):
        return iter(self.lines)


class FakeStreamContext:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response

    def __enter__(self) -> FakeResponse:
        return self.response

    def __exit__(self, *args: object) -> bool:
        return False


class FakeClient:
    def __init__(
        self,
        calls: list[tuple],
        *,
        sse_lines: list[str],
        json_body: dict,
        context_body: dict,
        context_status: int,
    ) -> None:
        self.calls = calls
        self.sse_lines = sse_lines
        self.json_body = json_body
        self.context_body = context_body
        self.context_status = context_status

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def stream(self, method: str, url: str, json: dict) -> FakeStreamContext:
        self.calls.append((method, url, json))
        return FakeStreamContext(FakeResponse(lines=self.sse_lines))

    def post(self, url: str, json: dict) -> FakeResponse:
        self.calls.append(("POST", url, json))
        return FakeResponse(body=self.json_body)

    def get(self, url: str) -> FakeResponse:
        self.calls.append(("GET", url, None))
        return FakeResponse(status_code=self.context_status, body=self.context_body)


def _json_body() -> dict:
    return {
        "estimation": "## Estimación",
        "model": "test-model",
        "provider": "anthropic",
        "usage": {
            "input_tokens": 3,
            "output_tokens": 5,
            "total_tokens": 8,
            "cost_usd": 0.0001,
        },
        "cache_hit": False,
        "duration_ms": 12.5,
    }


def _context_body() -> dict:
    return {
        "system_prompt": "SYSTEM PROMPT",
        "examples": [
            {"meeting_summary": "Reunión de ejemplo", "estimation": "## Ejemplo"}
        ],
    }


def _make_app(
    monkeypatch,
    *,
    base_url: str,
    sse_lines: list[str] | None = None,
    context_status: int = 200,
    cache_hit: bool | None = None,
):
    calls: list[tuple] = []
    body = _json_body()
    lines = sse_lines if sse_lines is not None else SSE_LINES
    if cache_hit is not None:
        body["cache_hit"] = cache_hit
        if cache_hit:
            body["usage"] = {
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
            }
        done_payload = json.loads(DONE)
        done_payload["cache_hit"] = cache_hit
        if cache_hit:
            done_payload["usage"] = body["usage"]
        lines = [
            "event: meta",
            f'data: {{"cache_hit": {str(cache_hit).lower()}}}',
            "",
            "event: delta",
            "data: ## Estimación",
            "",
            "event: done",
            "data: " + json.dumps(done_payload),
            "",
        ]

    def _factory(**kwargs):
        return FakeClient(
            calls,
            sse_lines=lines,
            json_body=body,
            context_body=_context_body(),
            context_status=context_status,
        )

    monkeypatch.setattr(client_module.httpx, "Client", _factory)
    monkeypatch.setenv("UI_API_BASE_URL", base_url)
    at = AppTest.from_file(APP_PATH, default_timeout=20).run()
    return at, calls


def test_chat_input_sends_and_persists_both_roles(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-1")

    assert len(at.chat_input) == 1
    at.chat_input[0].set_value(TEXT).run()

    assert not at.exception
    posts = [call for call in calls if call[0] == "POST"]
    assert posts == [
        ("POST", "http://ui-1/api/v1/estimate/stream", {"transcription": TEXT})
    ]
    assert [message["role"] for message in at.session_state.messages] == [
        "user",
        "assistant",
    ]
    assert at.session_state.messages[1]["text"] == "## Estimación"
    assert at.session_state.messages[1]["usage"]["input_tokens"] == 3
    assert at.session_state.messages[1]["created_at"]
    assert at.session_state.last_call["duration_ms"] == 12.5


def test_rerun_does_not_resend(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-2")
    at.chat_input[0].set_value(TEXT).run()

    at.radio[0].set_value("JSON").run()

    posts = [call for call in calls if call[0] == "POST"]
    assert len(posts) == 1


def test_replay_sends_the_same_transcription(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-3")
    at.chat_input[0].set_value(TEXT).run()
    assert at.session_state.last_transcription == TEXT

    at.run()
    at.button(key="replay").click().run()

    posts = [call for call in calls if call[0] == "POST"]
    assert len(posts) == 2
    assert posts[1][2] == {"transcription": TEXT}
    assert [message["role"] for message in at.session_state.messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_partial_error_is_not_added_to_history(monkeypatch) -> None:
    at, calls = _make_app(
        monkeypatch, base_url="http://ui-4", sse_lines=ERROR_LINES
    )

    at.chat_input[0].set_value(TEXT).run()

    assert [message["role"] for message in at.session_state.messages] == ["user"]
    assert at.session_state.last_transcription is None
    assert len([call for call in calls if call[0] == "POST"]) == 1


def test_json_mode_uses_the_json_endpoint(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-5")
    at.radio[0].set_value("JSON").run()

    at.chat_input[0].set_value(TEXT).run()

    posts = [call for call in calls if call[0] == "POST"]
    assert len(posts) == 1
    assert posts[0][1] == "http://ui-5/api/v1/estimate"


def test_context_error_does_not_block_estimation(monkeypatch) -> None:
    at, calls = _make_app(
        monkeypatch, base_url="http://ui-6", context_status=500
    )

    at.chat_input[0].set_value(TEXT).run()

    assert not at.exception
    assert [message["role"] for message in at.session_state.messages] == [
        "user",
        "assistant",
    ]
    assert len([call for call in calls if call[0] == "POST"]) == 1


def test_cache_entries_derives_pairs_and_skips_incomplete() -> None:
    transcription = "x" * 60
    messages = [
        {"role": "user", "text": transcription},
        {
            "role": "assistant",
            "text": "## App de inventario\nDetalle",
            "usage": {"input_tokens": 3, "output_tokens": 5, "cost_usd": 0.0001},
            "created_at": "2026-12-01T10:00:00+00:00",
        },
        {"role": "user", "text": "incompleta"},
        {"role": "assistant", "text": "## Parcial", "complete": False},
    ]

    entries = cache_entries(messages)

    assert len(entries) == 1
    assert entries[0]["title"] == "App de inventario"
    assert entries[0]["id"] == local_entry_id(transcription)
    assert entries[0]["usage"]["input_tokens"] == 3


def test_local_entry_id_is_stable_short_and_not_a_service_key() -> None:
    assert len(local_entry_id(TEXT)) == 12
    assert local_entry_id("  hola   mundo ") == local_entry_id("hola mundo")
    assert local_entry_id("hola mundo") != local_entry_id("hola mundo!")
    assert not local_entry_id(TEXT).startswith("estimation:v1:")
    assert title_from_estimation("texto sin encabezado") == "Estimación sin título"
    assert replay_badge(True) == ":material/bolt: Caché"
    assert replay_badge(False) == "Sin caché"


def test_cache_panel_starts_collapsed_and_toggle_sends_nothing(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-7")

    assert at.session_state.cache_panel_open is False
    at.button(key="cache_panel_toggle").click().run()

    assert at.session_state.cache_panel_open is True
    assert not [call for call in calls if call[0] == "POST"]


def test_cache_panel_empty_state_and_transition_css(monkeypatch) -> None:
    at, _ = _make_app(monkeypatch, base_url="http://ui-8")
    at.button(key="cache_panel_toggle").click().run()

    assert any("Aún no hay estimaciones en caché" in c.value for c in at.caption)
    assert any("cache-panel-slide" in html.value for html in at.html)


def test_cache_panel_lists_both_completed_estimations(monkeypatch) -> None:
    other = "y" * 60
    at, _ = _make_app(monkeypatch, base_url="http://ui-9")
    at.chat_input[0].set_value(TEXT).run()
    at.chat_input[0].set_value(other).run()
    at.button(key="cache_panel_toggle").click().run()

    keys = [button.key for button in at.button if button.key.startswith("cache_replay_")]
    assert len(keys) == 2
    assert any(local_entry_id(TEXT) in key for key in keys)
    assert any(local_entry_id(other) in key for key in keys)
    assert not any("estimation:v1:" in caption.value for caption in at.caption)


def test_regenerate_reuses_transcription_and_marks_hit(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-10", cache_hit=True)
    at.chat_input[0].set_value(TEXT).run()
    at.button(key="cache_panel_toggle").click().run()
    at.button(key=f"cache_replay_0_{local_entry_id(TEXT)}").click().run()

    posts = [call for call in calls if call[0] == "POST"]
    assert len(posts) == 2
    assert posts[1] == posts[0]
    assert any("Caché" in caption.value for caption in at.caption)
    assert not at.warning


def test_regenerate_without_hit_warns_and_keeps_real_badge(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-11")
    at.chat_input[0].set_value(TEXT).run()
    at.button(key="cache_panel_toggle").click().run()
    at.button(key=f"cache_replay_0_{local_entry_id(TEXT)}").click().run()

    assert any("ya no estaba en caché" in warning.value for warning in at.warning)
    assert any("Sin caché" in caption.value for caption in at.caption)
    assert len([call for call in calls if call[0] == "POST"]) == 2


def test_rerun_after_regenerate_does_not_resend(monkeypatch) -> None:
    at, calls = _make_app(monkeypatch, base_url="http://ui-12")
    at.chat_input[0].set_value(TEXT).run()
    at.button(key="cache_panel_toggle").click().run()
    at.button(key=f"cache_replay_0_{local_entry_id(TEXT)}").click().run()
    before = len([call for call in calls if call[0] == "POST"])

    at.run()

    assert len([call for call in calls if call[0] == "POST"]) == before
