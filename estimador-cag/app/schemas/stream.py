"""Payloads and stable error vocabulary for the SSE estimation stream."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from app.schemas.estimation import EstimationResult

ErrorCode = Literal[
    "timeout",
    "rate_limit",
    "upstream",
    "capacity",
    "config",
    "invalid_output",
    "input_rejected",
]

ERROR_CODES: tuple[ErrorCode, ...] = (
    "timeout",
    "rate_limit",
    "upstream",
    "capacity",
    "config",
    "invalid_output",
    "input_rejected",
)

# Reused by both the HTTP errors and the in-stream error events so the two
# transports never drift apart.
ERROR_DETAILS: dict[ErrorCode, str] = {
    "timeout": "El proveedor del LLM no respondió a tiempo",
    "rate_limit": "El servicio está saturado; reintenta más tarde",
    "capacity": "El servicio está saturado; reintenta más tarde",
    "upstream": "El proveedor del LLM no está disponible",
    "config": "Error de configuración del servicio LLM",
    "invalid_output": (
        "La estimación generada no cumple las reglas de coherencia; revisa el resultado "
        "y vuelve a intentarlo. Si se repite, comunica el request_id"
    ),
    "input_rejected": "La descripción no cumple las reglas de contenido del servicio",
}


def error_detail(code: ErrorCode, *, categories: tuple[str, ...] = ()) -> str:
    """Build the client-facing detail. Categories are safe; content is not."""
    detail = ERROR_DETAILS[code]
    if code == "input_rejected" and categories:
        suffix = ", ".join(f"category={category}" for category in sorted(set(categories)))
        detail = f"{detail} ({suffix})"
    return detail


class StreamMeta(BaseModel):
    """First event: tells the client whether the stream comes from the cache."""

    cache_hit: bool


class StreamDone(BaseModel):
    """Terminal event carrying the same contract as the JSON endpoint."""

    result: EstimationResult
    prompt_version: str


class StreamError(BaseModel):
    """Failure after the stream has been committed; HTTP status cannot change."""

    code: ErrorCode
    detail: str
    request_id: str


@dataclass(frozen=True)
class DoneEvent:
    result: StreamDone


@dataclass(frozen=True)
class ErrorEvent:
    error: StreamError


StreamEvent = DoneEvent | ErrorEvent
