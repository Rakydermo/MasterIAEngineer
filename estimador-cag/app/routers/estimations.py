import itertools
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.config import Settings, get_settings
from app.context.examples import ESTIMATION_EXAMPLES
from app.schemas.context import ContextExample, ContextResponse
from app.schemas.estimation import EstimationRequest, EstimationResponse, TokenUsage
from app.schemas.stream import (
    ERROR_DETAILS,
    DeltaEvent,
    DoneEvent,
    ErrorCode,
    ErrorEvent,
    StreamDone,
    StreamEvent,
    StreamMeta,
)
from app.services.cache import (
    Cache,
    build_cache_key,
    get_cache,
    normalize_transcription,
)
from app.services.llm_service import (
    MAX_TOKENS,
    TEMPERATURE,
    LLMCapacityError,
    LLMConfigError,
    LLMRateLimitError,
    LLMServiceError,
    LLMTimeoutError,
    LLMUpstreamError,
    _cache_hit,
    _cache_lookup,
    _elapsed_ms,
    _get_semaphore,
    _route_fields,
    _translate_error,
    build_system_prompt,
    generate_estimation,
    open_estimation_stream,
)

log = structlog.get_logger()

router = APIRouter(prefix="/api/v1", tags=["estimations"])

RETRY_AFTER_SECONDS = 5

STATUS_BY_CODE: dict[ErrorCode, int] = {
    "timeout": 504,
    "rate_limit": 503,
    "capacity": 503,
    "upstream": 502,
    "config": 500,
}
RETRY_CODES = ("rate_limit", "capacity")


def _error_code(exc: LLMServiceError) -> ErrorCode | None:
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMRateLimitError):
        return "rate_limit"
    if isinstance(exc, LLMCapacityError):
        return "capacity"
    if isinstance(exc, LLMConfigError):
        return "config"
    if isinstance(exc, LLMUpstreamError):
        return "upstream"
    return None


def _http_error(exc: LLMServiceError) -> HTTPException:
    """Map a service failure to a stable HTTP error without leaking provider detail."""
    code = _error_code(exc)
    if code is None:
        return HTTPException(status_code=500, detail="Error interno del servicio LLM")
    headers = (
        {"Retry-After": str(RETRY_AFTER_SECONDS)} if code in RETRY_CODES else None
    )
    return HTTPException(
        status_code=STATUS_BY_CODE[code],
        detail=ERROR_DETAILS[code],
        headers=headers,
    )


@router.get("/context", response_model=ContextResponse)
def get_context() -> ContextResponse:
    """Expose the active CAG prompt and its static examples without calling the LLM."""
    return ContextResponse(
        system_prompt=build_system_prompt(),
        examples=[
            ContextExample.model_validate(example) for example in ESTIMATION_EXAMPLES
        ],
    )


@router.post("/estimate", response_model=EstimationResponse)
def create_estimation(request: EstimationRequest) -> EstimationResponse:
    """Receive a meeting transcription and return a software project estimation."""
    try:
        result = generate_estimation(request.transcription)
    except LLMServiceError as exc:
        log.error(
            "estimation_endpoint_error",
            error_type=type(exc).__name__,
            request_id=structlog.contextvars.get_contextvars().get(
                "request_id", "unknown"
            ),
            **_route_fields(include_identity=True),
        )
        raise _http_error(exc) from exc

    return EstimationResponse(**result)


STREAM_DESCRIPTION = (
    "Estimación progresiva con Server-Sent Events. Eventos, en orden: "
    "`meta` con `cache_hit`; `delta` con fragmentos de markdown en texto crudo; "
    "`done` con model, provider, usage y cache_hit; o `error` con code, detail y "
    "request_id si el proveedor falla despues del primer fragmento. "
    "El cliente debe usar fetch con ReadableStream: EventSource no permite POST. "
    "No se emiten los campos SSE id ni retry porque el stream no es reanudable."
)


@dataclass
class StreamPreflight:
    """Work resolved before the response headers are committed."""

    request_id: str
    started: float
    settings: Settings
    messages: list[dict[str, str]]
    cache: Cache | None
    cache_key: str | None
    cached: dict[str, Any] | None = None
    iterator: Iterator[StreamEvent] | None = None
    first_event: StreamEvent | None = None


def stream_preflight(request: EstimationRequest) -> StreamPreflight:
    """Validate, resolve the cache and acquire capacity before streaming starts."""
    request_id = structlog.contextvars.get_contextvars().get("request_id", "unknown")
    started = time.perf_counter()
    settings = get_settings()
    messages = [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": normalize_transcription(request.transcription)},
    ]
    cache = get_cache()
    cache_key = (
        build_cache_key(
            messages, MAX_TOKENS, TEMPERATURE, settings.configured_models()
        )
        if cache is not None
        else None
    )

    cache_lookup_ms: float | None = None
    if cache is not None and cache_key is not None:
        cache_started = time.perf_counter()
        cached = _cache_lookup(cache, cache_key)
        cache_lookup_ms = round((time.perf_counter() - cache_started) * 1000, 1)
        if cached is not None:
            return StreamPreflight(
                request_id=request_id,
                started=started,
                settings=settings,
                messages=messages,
                cache=cache,
                cache_key=cache_key,
                cached=_cache_hit(cached, cache_key, started, cache_lookup_ms),
            )

    semaphore = _get_semaphore()
    if not semaphore.acquire(blocking=False):
        log.warning("llm_capacity_exhausted", max_concurrency=settings.LLM_MAX_CONCURRENCY)
        raise _http_error(LLMCapacityError("LLM concurrency limit reached"))

    iterator = open_estimation_stream(
        messages,
        settings,
        cache,
        cache_key,
        semaphore,
        request_id,
        cache_lookup_ms,
        started,
    )
    try:
        first_event = next(iterator)
    except StopIteration as exc:
        raise _http_error(LLMUpstreamError("empty stream")) from exc
    except LLMServiceError as exc:
        log.error(
            "estimation_endpoint_error",
            error_type=type(exc).__name__,
            request_id=request_id,
            **_route_fields(include_identity=True),
        )
        raise _http_error(exc) from exc
    except Exception as exc:
        translated = _translate_error(exc)
        log.error(
            "estimation_endpoint_error",
            error_type=type(translated).__name__,
            request_id=request_id,
            **_route_fields(include_identity=True),
        )
        raise _http_error(translated) from exc

    return StreamPreflight(
        request_id=request_id,
        started=started,
        settings=settings,
        messages=messages,
        cache=cache,
        cache_key=cache_key,
        iterator=iterator,
        first_event=first_event,
    )


@router.post(
    "/estimate/stream",
    response_class=EventSourceResponse,
    description=STREAM_DESCRIPTION,
)
def create_estimation_stream(
    preflight: Annotated[StreamPreflight, Depends(stream_preflight)],
) -> Iterator[ServerSentEvent]:
    """Stream a software estimation as Server-Sent Events."""
    if preflight.cached is not None:
        cached = preflight.cached
        yield ServerSentEvent(event="meta", data=StreamMeta(cache_hit=True).model_dump())
        yield ServerSentEvent(event="delta", raw_data=cached["estimation"])
        yield ServerSentEvent(
            event="done",
            data=StreamDone(
                model=cached["model"],
                provider=cached["provider"],
                usage=TokenUsage(**cached["usage"]),
                cache_hit=True,
                duration_ms=_elapsed_ms(preflight.started),
            ).model_dump(),
        )
        return

    yield ServerSentEvent(event="meta", data=StreamMeta(cache_hit=False).model_dump())
    events = itertools.chain(
        (preflight.first_event,) if preflight.first_event is not None else (),
        preflight.iterator or (),
    )
    for event in events:
        if isinstance(event, DeltaEvent):
            yield ServerSentEvent(event="delta", raw_data=event.text)
        elif isinstance(event, DoneEvent):
            yield ServerSentEvent(event="done", data=event.result.model_dump())
        elif isinstance(event, ErrorEvent):
            log.error(
                "estimation_stream_error",
                error_type=event.error.code,
                request_id=event.error.request_id,
                **_route_fields(include_identity=True),
            )
            yield ServerSentEvent(event="error", data=event.error.model_dump())
            return
