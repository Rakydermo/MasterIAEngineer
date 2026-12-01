"""UI flows driven through Streamlit's AppTest, without network or real keys."""

import json
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")

from streamlit.testing.v1 import AppTest  # noqa: E402

from frontend import client as client_module  # noqa: E402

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
):
    calls: list[tuple] = []

    def _factory(**kwargs):
        return FakeClient(
            calls,
            sse_lines=sse_lines if sse_lines is not None else SSE_LINES,
            json_body=_json_body(),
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
