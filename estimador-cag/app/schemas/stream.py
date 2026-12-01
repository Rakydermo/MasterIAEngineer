"""Payloads and stable error vocabulary for the SSE estimation stream."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.schemas.estimation import TokenUsage

ErrorCode = Literal["timeout", "rate_limit", "upstream", "capacity", "config"]

ERROR_CODES: tuple[ErrorCode, ...] = (
    "timeout",
    "rate_limit",
    "upstream",
    "capacity",
    "config",
)

# Reused by both the HTTP errors and the in-stream error events so the two
# transports never drift apart.
ERROR_DETAILS: dict[ErrorCode, str] = {
    "timeout": "El proveedor del LLM no respondió a tiempo",
    "rate_limit": "El servicio está saturado; reintenta más tarde",
    "capacity": "El servicio está saturado; reintenta más tarde",
    "upstream": "El proveedor del LLM no está disponible",
    "config": "Error de configuración del servicio LLM",
}


class StreamMeta(BaseModel):
    """First event: tells the client whether the stream comes from the cache."""

    cache_hit: bool


class StreamDone(BaseModel):
    """Terminal event carrying the same contract as the JSON endpoint."""

    model: str
    provider: str
    usage: TokenUsage
    cache_hit: bool = False
    duration_ms: float | None = None


class StreamError(BaseModel):
    """Failure after the stream has been committed; HTTP status cannot change."""

    code: ErrorCode
    detail: str
    request_id: str


@dataclass(frozen=True)
class DeltaEvent:
    text: str


@dataclass(frozen=True)
class DoneEvent:
    result: StreamDone


@dataclass(frozen=True)
class ErrorEvent:
    error: StreamError


StreamEvent = DeltaEvent | DoneEvent | ErrorEvent
