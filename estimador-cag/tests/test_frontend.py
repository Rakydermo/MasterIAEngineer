"""Tests for the Streamlit client and presentation logic, without network."""

from __future__ import annotations

import json

import pytest

from frontend import client
from frontend.client import (
    ApiError,
    ErrorEvent,
    MetaEvent,
    StreamSession,
    api_base_url,
    decode_frame,
    estimate_json,
    fetch_context,
    iter_sse_frames,
)
from frontend.presentation import (
    DEFAULT_MODE,
    MODES,
    cache_badge,
    duration_text,
    is_complete,
    last_call_text,
    metadata_text,
    new_metrics,
    record_estimation,
    request_payload,
)

DONE_DATA = json.dumps(
    {
        "model": "claude-haiku-4-5",
        "provider": "anthropic",
        "usage": {"input_tokens": 3, "output_tokens": 5, "total_tokens": 8},
        "cache_hit": False,
    }
)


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
        self.headers = {"x-request-id": "rid-123"} if headers is None else headers
        self.lines = lines or []
        self.body = body or {}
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
    def __init__(self, response: FakeResponse, calls: list[tuple]) -> None:
        self.response = response
        self.calls = calls

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def stream(self, method: str, url: str, json: dict) -> FakeStreamContext:
        self.calls.append((method, url, json))
        return FakeStreamContext(self.response)

    def post(self, url: str, json: dict) -> FakeResponse:
        self.calls.append(("POST", url, json))
        return self.response

    def get(self, url: str) -> FakeResponse:
        self.calls.append(("GET", url, None))
        return self.response


def test_api_base_url_default_and_override(monkeypatch) -> None:
    monkeypatch.delenv(client.BASE_URL_ENV, raising=False)
    assert api_base_url() == client.DEFAULT_BASE_URL
    monkeypatch.setenv(client.BASE_URL_ENV, "http://localhost:9000/")
    assert api_base_url() == "http://localhost:9000"


def test_iter_sse_frames_joins_data_and_discards_id_and_retry() -> None:
    lines = [
        "event: meta",
        'data: {"cache_hit": false}',
        "",
        "id: 7",
        "retry: 100",
        "event: delta",
        "data: ## Título",
        "data: segunda línea",
        "",
        "event: done",
        "data: " + DONE_DATA,
        "",
    ]
    frames = list(iter_sse_frames(lines))
    assert [frame.event for frame in frames] == ["meta", "delta", "done"]
    assert frames[1].data == "## Título\nsegunda línea"


def test_decode_frame_produces_typed_events() -> None:
    meta = decode_frame(client.SSEFrame("meta", '{"cache_hit": true}'))
    done = decode_frame(client.SSEFrame("done", DONE_DATA))
    error = decode_frame(
        client.SSEFrame(
            "error",
            '{"code": "upstream", "detail": "No disponible", "request_id": "rid"}',
        )
    )
    assert isinstance(meta, MetaEvent) and meta.cache_hit is True
    assert isinstance(done, client.DoneEvent) and done.provider == "anthropic"
    assert isinstance(error, ErrorEvent) and error.code == "upstream"
    assert decode_frame(client.SSEFrame("message", "ignored")) is None


def test_stream_session_yields_fragments_and_keeps_request_id(monkeypatch) -> None:
    lines = [
        "event: meta",
        'data: {"cache_hit": false}',
        "",
        "event: delta",
        "data: ## ",
        "",
        "event: delta",
        "data: Estimación",
        "",
        "event: done",
        "data: " + DONE_DATA,
        "",
    ]
    calls: list[tuple] = []
    monkeypatch.setattr(
        client.httpx, "Client", lambda **_: FakeClient(FakeResponse(lines=lines), calls)
    )
    session = StreamSession("x" * 60, base_url="http://svc", timeout_s=5)

    assert list(session.chunks()) == ["## ", "Estimación"]
    assert session.request_id == "rid-123"
    assert session.meta is not None and session.meta.cache_hit is False
    assert session.done is not None and session.done.model == "claude-haiku-4-5"
    assert session.error is None
    assert calls == [
        (
            "POST",
            "http://svc/api/v1/estimate/stream",
            {"transcription": "x" * 60},
        )
    ]


def test_stream_http_error_is_exposed_before_any_chunk(monkeypatch) -> None:
    response = FakeResponse(
        status_code=422, body={"detail": "Transcripción demasiado corta"}
    )
    monkeypatch.setattr(
        client.httpx, "Client", lambda **_: FakeClient(response, [])
    )

    with pytest.raises(ApiError) as raised:
        list(StreamSession("corta").chunks())

    assert raised.value.status_code == 422
    assert raised.value.detail == "Transcripción demasiado corta"
    assert raised.value.request_id == "rid-123"


def test_estimate_json_success_and_error(monkeypatch) -> None:
    body = {
        "estimation": "## Estimación",
        "model": "m",
        "provider": "anthropic",
        "usage": {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
        "cache_hit": False,
    }
    calls: list[tuple] = []
    monkeypatch.setattr(
        client.httpx,
        "Client",
        lambda **_: FakeClient(FakeResponse(body=body), calls),
    )
    result, request_id = estimate_json("x" * 60, base_url="http://svc")

    assert result == body
    assert request_id == "rid-123"
    assert calls == [("POST", "http://svc/api/v1/estimate", {"transcription": "x" * 60})]

    error = FakeResponse(status_code=422, body={"detail": "Inválida"})
    monkeypatch.setattr(client.httpx, "Client", lambda **_: FakeClient(error, []))
    with pytest.raises(ApiError) as raised:
        estimate_json("corta")

    assert raised.value.status_code == 422
    assert raised.value.detail == "Inválida"


def test_default_mode_is_streaming() -> None:
    assert DEFAULT_MODE == "SSE"
    assert MODES == ("SSE", "JSON")


def test_cache_hit_streams_one_full_delta(monkeypatch) -> None:
    lines = [
        "event: meta",
        'data: {"cache_hit": true}',
        "",
        "event: delta",
        "data: ## Estimación cacheada",
        "",
        "event: done",
        "data: " + DONE_DATA.replace('"cache_hit": false', '"cache_hit": true'),
        "",
    ]
    monkeypatch.setattr(
        client.httpx, "Client", lambda **_: FakeClient(FakeResponse(lines=lines), [])
    )
    session = StreamSession("x" * 60)

    chunks = list(session.chunks())

    assert chunks == ["## Estimación cacheada"]
    assert cache_badge(session.meta.cache_hit if session.meta else None) == "HIT"


def test_metadata_text_covers_hit_miss_and_null_cost() -> None:
    hit = metadata_text(
        cache_hit=True,
        model="m",
        provider="anthropic",
        usage={"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
        request_id="rid-123",
    )
    assert "HIT" in hit and "$0.000000" in hit and "`rid-123`" in hit

    miss = metadata_text(
        cache_hit=False,
        model="m",
        provider="anthropic",
        usage={"input_tokens": 3, "output_tokens": 5, "cost_usd": None},
        request_id="rid-123",
    )
    assert "MISS" in miss and "tokens 3/5" in miss and "no disponible" in miss


def test_stream_error_keeps_partial_text_out_of_history(monkeypatch) -> None:
    lines = [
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
    monkeypatch.setattr(
        client.httpx, "Client", lambda **_: FakeClient(FakeResponse(lines=lines), [])
    )
    session = StreamSession("x" * 60)
    chunks = list(session.chunks())

    assert chunks == ["texto parcial"]
    assert session.error is not None and session.error.code == "upstream"
    assert session.done is None
    assert is_complete(session.done is not None, session.error is not None) is False


def test_metrics_accumulate_without_sending_history() -> None:
    metrics = new_metrics()
    metrics = record_estimation(
        metrics,
        cache_hit=False,
        usage={"input_tokens": 10, "output_tokens": 5, "cost_usd": 0.1},
    )
    metrics = record_estimation(
        metrics,
        cache_hit=True,
        usage={"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
    )

    assert metrics == {
        "requests": 2,
        "hits": 1,
        "input_tokens": 10,
        "output_tokens": 5,
        "cost_usd": 0.1,
    }
    assert request_payload("otra transcripción") == {"transcription": "otra transcripción"}


def test_fetch_context_uses_get_and_returns_the_body(monkeypatch) -> None:
    body = {"system_prompt": "S", "examples": []}
    calls: list[tuple] = []
    monkeypatch.setattr(
        client.httpx, "Client", lambda **_: FakeClient(FakeResponse(body=body), calls)
    )

    assert fetch_context("http://svc") == body
    assert calls == [("GET", "http://svc/api/v1/context", None)]


def test_fetch_context_raises_api_error(monkeypatch) -> None:
    response = FakeResponse(status_code=500, body={"detail": "Fallo"})
    monkeypatch.setattr(client.httpx, "Client", lambda **_: FakeClient(response, []))

    with pytest.raises(ApiError) as raised:
        fetch_context("http://svc")

    assert raised.value.status_code == 500
    assert raised.value.detail == "Fallo"


def test_done_event_keeps_optional_duration() -> None:
    payload = json.loads(DONE_DATA)
    payload["duration_ms"] = 9.5
    done = decode_frame(client.SSEFrame("done", json.dumps(payload)))

    assert done.duration_ms == 9.5
    assert decode_frame(client.SSEFrame("done", DONE_DATA)).duration_ms is None


def test_duration_and_last_call_text() -> None:
    assert duration_text(None) == "no disponible"
    assert duration_text(10.0) == "10 ms"
    assert last_call_text(None) == "Sin llamadas aún"

    text = last_call_text(
        {
            "model": "m",
            "provider": "anthropic",
            "usage": {"input_tokens": 3, "output_tokens": 5},
            "duration_ms": 10.0,
        }
    )
    assert "anthropic/m" in text
    assert "tokens 3/5" in text
    assert "10 ms" in text
