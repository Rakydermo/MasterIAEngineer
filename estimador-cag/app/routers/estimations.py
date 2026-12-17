import itertools
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.config import Settings, get_settings
from app.prompts.loader import DEFAULT_PROMPT_VERSION
from app.schemas.estimation import EstimationRequest, EstimationResponse
from app.schemas.stream import (
    DoneEvent,
    ErrorCode,
    ErrorEvent,
    StreamDone,
    StreamEvent,
    StreamMeta,
)
from app.services.cache import Cache, build_bucket_key, get_cache, semantic_lookup
from app.services.guardrails import guardrail_policy_version
from app.services.llm_service import (
    MAX_TOKENS,
    TEMPERATURE,
    LLMCapacityError,
    LLMConfigError,
    LLMInputRejectedError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMServiceError,
    LLMTimeoutError,
    LLMUpstreamError,
    _cache_hit,
    _get_semaphore,
    _log_observed_hit,
    _messages_for,
    _route_fields,
    _serves_hit,
    _translate_error,
    check_input_guardrails,
    error_detail_for,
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
    "invalid_output": 502,
    "input_rejected": 400,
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
    if isinstance(exc, LLMInvalidOutputError):
        return "invalid_output"
    if isinstance(exc, LLMInputRejectedError):
        return "input_rejected"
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
        detail=error_detail_for(exc, code),
        headers=headers,
    )


@router.post("/estimate", response_model=EstimationResponse)
def create_estimation(request: EstimationRequest) -> EstimationResponse:
    """Receive a typed estimation request and return the validated structured result."""
    try:
        result = generate_estimation(request)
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

    return EstimationResponse(
        result=result["result"], prompt_version=result["prompt_version"]
    )


STREAM_DESCRIPTION = (
    "Estimación estructurada con Server-Sent Events. Eventos, en orden: "
    "`meta` con `cache_hit`; `done` con result y prompt_version; o `error` con "
    "code, detail y request_id si el proveedor falla despues del primer evento. "
    "No se emiten eventos `delta`: el resultado se valida completo antes del "
    "primer evento. El cliente debe usar fetch con ReadableStream: EventSource "
    "no permite POST. No se emiten los campos SSE id ni retry porque el stream "
    "no es reanudable."
)


@dataclass
class StreamPreflight:
    """Work resolved before the response headers are committed."""

    request_id: str
    started: float
    settings: Settings
    messages: list[dict[str, str]]
    cache: Cache | None
    bucket: str | None
    cached: dict[str, Any] | None = None
    iterator: Iterator[StreamEvent] | None = None
    first_event: StreamEvent | None = None


def stream_preflight(request: EstimationRequest) -> StreamPreflight:
    """Validate, resolve the cache and acquire capacity before streaming starts."""
    request_id = structlog.contextvars.get_contextvars().get("request_id", "unknown")
    started = time.perf_counter()
    settings = get_settings()
    try:
        check_input_guardrails(request, settings)
    except LLMServiceError as exc:
        raise _http_error(exc) from exc
    messages = _messages_for(request)
    cache = get_cache()
    bucket = (
        build_bucket_key(
            request,
            MAX_TOKENS,
            TEMPERATURE,
            settings.configured_models(),
            DEFAULT_PROMPT_VERSION,
            settings,
            guardrail_policy_version=guardrail_policy_version(
                settings, DEFAULT_PROMPT_VERSION
            ),
        )
        if cache is not None
        else None
    )
    lookup = (
        semantic_lookup(cache, request.description, bucket) if bucket is not None else None
    )

    if lookup is not None and lookup.hit is not None:
        if _serves_hit(lookup.hit, settings):
            return StreamPreflight(
                request_id=request_id,
                started=started,
                settings=settings,
                messages=messages,
                cache=cache,
                bucket=bucket,
                cached=_cache_hit(lookup.hit, bucket, started, lookup),
            )
        _log_observed_hit(lookup.hit, bucket, lookup, started)

    semaphore = _get_semaphore()
    if not semaphore.acquire(blocking=False):
        log.warning("llm_capacity_exhausted", max_concurrency=settings.LLM_MAX_CONCURRENCY)
        raise _http_error(LLMCapacityError("LLM concurrency limit reached"))

    iterator = open_estimation_stream(
        messages,
        settings,
        cache,
        bucket,
        semaphore,
        request_id,
        description=request.description,
        vector=lookup.vector if lookup is not None else None,
        cache_lookup_ms=lookup.lookup_ms if lookup is not None else None,
        embedding_ms=lookup.embedding_ms if lookup is not None else None,
        started=started,
        prompt_version=DEFAULT_PROMPT_VERSION,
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
        bucket=bucket,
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
        yield ServerSentEvent(
            event="done",
            data=StreamDone(
                result=cached["result"],
                prompt_version=cached.get("prompt_version", DEFAULT_PROMPT_VERSION),
            ).model_dump(mode="json"),
        )
        return

    yield ServerSentEvent(event="meta", data=StreamMeta(cache_hit=False).model_dump())
    events = itertools.chain(
        (preflight.first_event,) if preflight.first_event is not None else (),
        preflight.iterator or (),
    )
    for event in events:
        if isinstance(event, DoneEvent):
            yield ServerSentEvent(event="done", data=event.result.model_dump(mode="json"))
        elif isinstance(event, ErrorEvent):
            log.error(
                "estimation_stream_error",
                error_type=event.error.code,
                request_id=event.error.request_id,
                **_route_fields(include_identity=True),
            )
            yield ServerSentEvent(event="error", data=event.error.model_dump())
            return
