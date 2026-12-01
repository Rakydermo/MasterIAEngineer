"""HTTP client and typed SSE parser used by the Streamlit UI."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from frontend.presentation import request_payload

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_S = 300.0
BASE_URL_ENV = "UI_API_BASE_URL"
TIMEOUT_ENV = "UI_TIMEOUT_S"


def api_base_url() -> str:
    """Return the configured service URL, without a trailing slash."""
    return os.getenv(BASE_URL_ENV, DEFAULT_BASE_URL).rstrip("/")


def client_timeout_s() -> float:
    """Return the read timeout, wide enough for a full streaming response."""
    return float(os.getenv(TIMEOUT_ENV, str(DEFAULT_TIMEOUT_S)))


class ApiError(Exception):
    """A service error that happened before the stream was committed."""

    def __init__(self, detail: str, status_code: int, request_id: str | None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.request_id = request_id


@dataclass(frozen=True)
class SSEFrame:
    """One event block from an SSE body."""

    event: str
    data: str


@dataclass(frozen=True)
class MetaEvent:
    cache_hit: bool


@dataclass(frozen=True)
class DeltaEvent:
    text: str


@dataclass(frozen=True)
class DoneEvent:
    model: str
    provider: str
    usage: dict[str, Any]
    cache_hit: bool
    duration_ms: float | None = None


@dataclass(frozen=True)
class ErrorEvent:
    code: str
    detail: str
    request_id: str


StreamEvent = MetaEvent | DeltaEvent | DoneEvent | ErrorEvent


def _field_value(text: str) -> str:
    """Remove exactly one leading space, as required by the SSE format."""
    return text[1:] if text.startswith(" ") else text


def iter_sse_frames(lines: Iterable[str]) -> Iterator[SSEFrame]:
    """Group SSE lines into frames, ignoring the id and retry fields."""
    event = "message"
    data: list[str] = []
    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        if not line:
            if data or event != "message":
                yield SSEFrame(event=event, data="\n".join(data))
            event, data = "message", []
            continue
        if line.startswith("event:"):
            event = _field_value(line[len("event:") :])
        elif line.startswith("data:"):
            data.append(_field_value(line[len("data:") :]))
    if data or event != "message":
        yield SSEFrame(event=event, data="\n".join(data))


def decode_frame(frame: SSEFrame) -> StreamEvent | None:
    """Turn a frame into a typed event; unknown events are ignored."""
    if frame.event == "meta":
        return MetaEvent(cache_hit=bool(json.loads(frame.data)["cache_hit"]))
    if frame.event == "delta":
        return DeltaEvent(text=frame.data)
    if frame.event == "done":
        payload = json.loads(frame.data)
        return DoneEvent(
            model=payload["model"],
            provider=payload["provider"],
            usage=payload["usage"],
            cache_hit=bool(payload.get("cache_hit", False)),
            duration_ms=payload.get("duration_ms"),
        )
    if frame.event == "error":
        payload = json.loads(frame.data)
        return ErrorEvent(
            code=payload["code"],
            detail=payload["detail"],
            request_id=payload["request_id"],
        )
    return None


def _error_detail(response: httpx.Response) -> str:
    """Read the stable detail from an HTTP error body."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return str(detail) if detail else response.text or "Error del servicio"


@dataclass
class StreamSession:
    """State of a streaming request, filled while its chunks are consumed."""

    transcription: str
    base_url: str = field(default_factory=api_base_url)
    timeout_s: float = field(default_factory=client_timeout_s)
    request_id: str | None = None
    meta: MetaEvent | None = None
    done: DoneEvent | None = None
    error: ErrorEvent | None = None

    def chunks(self) -> Iterator[str]:
        """Yield estimation fragments and record the terminal events."""
        with httpx.Client(timeout=self.timeout_s) as client:
            with client.stream(
                "POST",
                f"{self.base_url}/api/v1/estimate/stream",
                json=request_payload(self.transcription),
            ) as response:
                self.request_id = response.headers.get("x-request-id")
                if response.status_code >= 400:
                    raise ApiError(
                        _error_detail(response), response.status_code, self.request_id
                    )
                for frame in iter_sse_frames(response.iter_lines()):
                    event = decode_frame(frame)
                    if isinstance(event, MetaEvent):
                        self.meta = event
                    elif isinstance(event, DeltaEvent):
                        yield event.text
                    elif isinstance(event, DoneEvent):
                        self.done = event
                    elif isinstance(event, ErrorEvent):
                        self.error = event


def estimate_json(
    transcription: str,
    base_url: str | None = None,
    timeout_s: float | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Call the JSON endpoint and return its body and request id."""
    url = base_url or api_base_url()
    timeout = timeout_s if timeout_s is not None else client_timeout_s()
    with httpx.Client(timeout=timeout) as client:
        response = client.post(
            f"{url}/api/v1/estimate", json=request_payload(transcription)
        )
    request_id = response.headers.get("x-request-id")
    if response.status_code >= 400:
        raise ApiError(_error_detail(response), response.status_code, request_id)
    return response.json(), request_id


def fetch_context(base_url: str | None = None, timeout_s: float | None = None) -> dict:
    """Read the static CAG context exposed by the service, without sending data."""
    url = base_url or api_base_url()
    timeout = timeout_s if timeout_s is not None else 10.0
    with httpx.Client(timeout=timeout) as client:
        response = client.get(f"{url}/api/v1/context")
    request_id = response.headers.get("x-request-id")
    if response.status_code >= 400:
        raise ApiError(_error_detail(response), response.status_code, request_id)
    return response.json()
