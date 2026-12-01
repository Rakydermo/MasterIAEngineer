import contextvars
import threading
import time
from collections.abc import Iterator, Mapping
from types import SimpleNamespace
from typing import Any

import httpx
import litellm
import structlog
from litellm import Router
from litellm.router import RetryPolicy

from app.config import Settings, get_settings, split_model_id
from app.context.examples import ESTIMATION_EXAMPLES, format_examples_for_prompt
from app.schemas.estimation import TokenUsage
from app.schemas.stream import (
    ERROR_DETAILS,
    DeltaEvent,
    DoneEvent,
    ErrorCode,
    ErrorEvent,
    StreamDone,
    StreamError,
    StreamEvent,
)
from app.services.cache import (
    Cache,
    build_cache_key,
    get_cache,
    normalize_transcription,
    prompt_fingerprint,
    reset_cache_state,
    short_cache_key,
)

litellm.telemetry = False
litellm.suppress_debug_info = True
litellm.drop_params = True

log = structlog.get_logger()

MODEL_ALIAS = "estimator"
MAX_TOKENS = 4000
TEMPERATURE = 0.0
UNKNOWN = "unknown"
TRUNCATION_FINISH_REASONS = frozenset({"length", "max_tokens"})

_state_lock = threading.Lock()
_router: Router | None = None
_semaphore: threading.BoundedSemaphore | None = None
_last_attempt: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "llm_last_attempt", default=None
)
_attempts: contextvars.ContextVar[list[dict[str, Any]] | None] = contextvars.ContextVar(
    "llm_attempts", default=None
)


class LLMServiceError(Exception):
    """Base class for every failure of the LLM layer."""


class LLMTimeoutError(LLMServiceError):
    """The provider did not answer within the configured budget."""


class LLMRateLimitError(LLMServiceError):
    """The provider rejected the call due to rate limiting."""


class LLMUpstreamError(LLMServiceError):
    """The provider failed or could not be reached."""


class LLMConfigError(LLMServiceError):
    """Credentials or request configuration were rejected."""


class LLMCapacityError(LLMServiceError):
    """The local concurrency limit is exhausted."""


def build_system_prompt() -> str:
    """Construct the system prompt with role definition and reference examples."""
    examples_text = format_examples_for_prompt(ESTIMATION_EXAMPLES)
    return (
        "You are a senior software consultant with 15+ years of experience in project "
        "estimation. Your task is to produce a detailed software project estimation based "
        "on a meeting transcription provided by the user.\n\n"
        "Below are reference estimations from previous projects. Use them as a guide for "
        "structure, level of detail, and realistic pricing. Adapt the content to match the "
        "specific project described in the transcription.\n\n"
        "Your output MUST follow this exact format:\n"
        "- Project title as an H2 heading\n"
        "- A task breakdown table with columns: Task, Hours, Cost (EUR)\n"
        "- Total hours\n"
        "- Total cost in EUR\n"
        "- Recommended team composition\n"
        "- Estimated duration in weeks\n\n"
        "Use a developer rate of approximately 62.50 EUR/hour (500 EUR/day) and a designer "
        "rate of approximately 50 EUR/hour (400 EUR/day). Provide realistic, well-justified "
        "numbers.\n\n"
        f"{examples_text}"
    )


def _build_timeout(settings: Settings) -> httpx.Timeout:
    """Build the per-attempt timeout budget for a deployment."""
    return httpx.Timeout(
        connect=settings.LLM_CONNECT_TIMEOUT_S,
        write=settings.LLM_WRITE_TIMEOUT_S,
        read=settings.LLM_READ_TIMEOUT_S,
        pool=settings.LLM_POOL_TIMEOUT_S,
    )


def _api_key_for(settings: Settings, provider: str) -> str | None:
    """Return the API key configured for a provider."""
    return settings.ANTHROPIC_API_KEY if provider == "anthropic" else settings.OPENAI_API_KEY


def _build_model_list(settings: Settings) -> list[dict[str, Any]]:
    """Build the LiteLLM deployment list from settings, ordered by priority."""
    deployments: list[dict[str, Any]] = []
    for order, model in enumerate(settings.configured_models(), start=1):
        provider, _ = split_model_id(model)
        deployments.append(
            {
                "model_name": MODEL_ALIAS,
                "litellm_params": {
                    "model": model,
                    "api_key": _api_key_for(settings, provider),
                    "order": order,
                    "timeout": _build_timeout(settings),
                },
            }
        )
    return deployments


def _get_router() -> Router:
    """Return the process-wide Router, building it on first use."""
    global _router
    if _router is None:
        with _state_lock:
            if _router is None:
                settings = get_settings()
                _router = Router(
                    model_list=_build_model_list(settings),
                    num_retries=settings.LLM_MAX_RETRIES,
                    retry_policy=RetryPolicy(DefaultRetries=settings.LLM_MAX_RETRIES),
                    cache_responses=False,
                )
    return _router


def _get_semaphore() -> threading.BoundedSemaphore:
    """Return the process-wide concurrency limiter, building it on first use."""
    global _semaphore
    if _semaphore is None:
        with _state_lock:
            if _semaphore is None:
                _semaphore = threading.BoundedSemaphore(get_settings().LLM_MAX_CONCURRENCY)
    return _semaphore


def _attempt_from_litellm(kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """Extract stable route fields from a LiteLLM input callback payload."""
    params = kwargs.get("litellm_params") or {}
    metadata = params.get("metadata") or {}
    deployment = str(metadata.get("deployment") or UNKNOWN)
    model = str(kwargs.get("model") or deployment)
    provider = kwargs.get("custom_llm_provider") or (
        split_model_id(deployment)[0] if deployment != UNKNOWN else UNKNOWN
    )
    return {
        "provider": str(provider),
        "model": model,
        "deployment": deployment,
        "retries": int(metadata.get("attempted_retries") or 0),
        "fallbacks": int(metadata.get("attempted_fallbacks") or 0),
    }


def _record_llm_attempt(kwargs: Mapping[str, Any]) -> None:
    """Log one event per provider attempt and remember the latest for the result."""
    attempt = _attempt_from_litellm(kwargs)
    _last_attempt.set(attempt)
    _attempts.set([*(_attempts.get() or []), attempt])
    log.info("llm_attempt_started", **attempt)


# litellm 1.111.0 exposes stable per-attempt data only through input callbacks.
litellm.logging_callback_manager.add_litellm_input_callback(_record_llm_attempt)


def _route_fields(*, include_identity: bool = False) -> dict[str, Any]:
    """Describe the real deployment path of the current call."""
    attempts = _attempts.get() or []
    attempt = _last_attempt.get() or (attempts[-1] if attempts else None)
    provider = attempt["provider"] if attempt else UNKNOWN
    model = attempt["model"] if attempt else UNKNOWN
    retries = max((item["retries"] for item in attempts), default=0)
    fallbacks = max((item["fallbacks"] for item in attempts), default=0)
    fields = {
        "deployment": attempt["deployment"] if attempt else UNKNOWN,
        "retries": retries,
        "fallbacks": fallbacks,
        "fallback": fallbacks > 0,
        "attempt_provider": provider,
        "attempt_model": model,
    }
    if include_identity:
        fields["provider"] = provider
        fields["model"] = model
    return fields


def _finish_reason(response: Any) -> str:
    """Normalize the completion reason; absent means unknown, not truncated."""
    choices = getattr(response, "choices", None)
    choice = choices[0] if choices else None
    reason = getattr(choice, "finish_reason", None) if choice is not None else None
    return str(reason) if reason else UNKNOWN


def _is_truncated(reason: str) -> bool:
    """Return whether the provider stopped because of the token limit."""
    return reason.lower() in TRUNCATION_FINISH_REASONS


def reset_llm_state() -> None:
    """Drop the cached Router and semaphore (tests and settings reloads)."""
    global _router, _semaphore
    with _state_lock:
        _router = None
        _semaphore = None
    _last_attempt.set(None)
    _attempts.set([])
    reset_cache_state()


def _call_router(messages: list[dict[str, str]]) -> Any:
    """Call the configured model alias through the Router."""
    try:
        return _get_router().completion(
            model=MODEL_ALIAS,
            messages=messages,
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
        )
    except LLMServiceError:
        raise
    except Exception as exc:
        raise _translate_error(exc) from exc


def _translate_error(exc: Exception) -> LLMServiceError:
    """Map a provider/library exception to the service error hierarchy.

    ``litellm.Timeout`` subclasses ``APIConnectionError``, so the timeout check
    must come first or every timeout would be classified as an upstream failure.
    """
    from litellm import exceptions as le

    if isinstance(exc, (le.Timeout, httpx.TimeoutException)):
        return LLMTimeoutError(f"LLM request timed out: {exc}")
    if isinstance(exc, le.RateLimitError):
        return LLMRateLimitError(f"LLM provider rate limited: {exc}")
    if isinstance(
        exc,
        (
            le.AuthenticationError,
            le.PermissionDeniedError,
            le.BadRequestError,
            le.ContextWindowExceededError,
        ),
    ):
        return LLMConfigError(f"LLM configuration rejected: {exc}")
    if isinstance(
        exc,
        (
            le.APIConnectionError,
            le.InternalServerError,
            le.ServiceUnavailableError,
            le.BadGatewayError,
        ),
    ):
        return LLMUpstreamError(f"LLM provider unavailable: {exc}")
    return LLMUpstreamError(f"LLM call failed: {exc}")


def _provider_table(settings: Settings) -> dict[str, str]:
    """Map both the prefixed and bare model ids to their provider."""
    table: dict[str, str] = {}
    for model in settings.configured_models():
        provider, name = split_model_id(model)
        table[model] = provider
        table[name] = provider
    return table


def _resolve_provider(model: str, settings: Settings) -> str:
    """Resolve which provider served the response.

    Providers answer with dated snapshots (``claude-haiku-4-5-20251001``,
    ``gpt-4o-mini-2024-07-18``), so an exact match is not enough: fall back to
    the longest configured model name that prefixes the answered one.
    """
    table = _provider_table(settings)
    provider = table.get(model)
    if provider:
        return provider

    candidates = sorted(
        (
            (name, candidate)
            for name, candidate in table.items()
            if model.startswith(f"{name}-")
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    if candidates:
        return candidates[0][1]

    log.warning("llm_provider_unresolved", model=model)
    return split_model_id(settings.LLM_MODEL)[0]


def _completion_cost(response: Any) -> float | None:
    """Return the estimated cost of a completion, or None if unavailable."""
    try:
        cost = litellm.completion_cost(completion_response=response)
    except Exception as exc:  # pragma: no cover - depends on the pricing table
        # The exception repr echoes the completion, which must not reach logs.
        log.warning("llm_cost_unavailable", error_type=type(exc).__name__)
        return None
    # 8 decimals keep the API clean; the price table works at per-token scale.
    return round(cost, 8) if cost is not None else None


def _normalize_response(
    response: Any, settings: Settings, finish_reason: str
) -> dict[str, Any]:
    """Turn a LiteLLM response into the service contract."""
    usage = getattr(response, "usage", None)
    input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or (input_tokens + output_tokens))

    model = getattr(response, "model", None) or settings.LLM_MODEL
    provider = _resolve_provider(model, settings)
    cost = _completion_cost(response)

    log.info(
        "llm_response_received",
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cost_usd=cost,
        finish_reason=finish_reason,
    )

    result = {
        "estimation": response.choices[0].message.content,
        "model": model,
        "provider": provider,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "cost_usd": cost,
        },
        "cache_hit": False,
    }
    return result


def _log_failure(
    exc: LLMServiceError,
    started: float,
    *,
    cache_lookup_ms: float | None = None,
    provider_ms: float | None = None,
) -> None:
    """Log a failed call with the full detail; the client only sees a fixed message."""
    log.error(
        "estimation_failed",
        outcome=f"error:{type(exc).__name__}",
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
        error_type=type(exc).__name__,
        error=str(exc),
        cache_lookup_ms=cache_lookup_ms,
        provider_ms=provider_ms,
        **_route_fields(include_identity=True),
    )


def _elapsed_ms(started: float | None) -> float | None:
    """Return elapsed milliseconds, or None when timing is unavailable."""
    if started is None:
        return None
    try:
        return round((time.perf_counter() - started) * 1000, 1)
    except Exception:  # pragma: no cover - perf_counter does not normally fail
        return None


def _cache_lookup(cache: Cache, key: str) -> dict[str, Any] | None:
    """Read the cache, treating any failure as a miss."""
    try:
        return cache.get(key)
    except Exception as exc:
        log.warning("cache_unavailable", operation="get", error=str(exc))
        return None


def _cache_store(cache: Cache, key: str, result: dict[str, Any]) -> None:
    """Persist a successful estimation, ignoring cache failures."""
    entry = {
        "estimation": result["estimation"],
        "model": result["model"],
        "provider": result["provider"],
        "usage": dict(result["usage"]),
    }
    try:
        cache.set(key, entry)
    except Exception as exc:
        log.warning("cache_unavailable", operation="set", error=str(exc))


def _cache_hit(
    cached: dict[str, Any],
    cache_key: str,
    started: float,
    cache_lookup_ms: float | None = None,
) -> dict[str, Any]:
    """Build the service contract for a response served from the cache."""
    result = {
        "estimation": cached["estimation"],
        "model": cached["model"],
        "provider": cached["provider"],
        "usage": {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cost_usd": 0.0,
        },
        "cache_hit": True,
        "duration_ms": _elapsed_ms(started),
    }
    log.info(
        "estimation_completed",
        outcome="cache_hit",
        duration_ms=result["duration_ms"],
        cache_hit=True,
        cache_key=short_cache_key(cache_key),
        cost_avoided_usd=cached.get("usage", {}).get("cost_usd"),
        cache_lookup_ms=cache_lookup_ms,
        provider=result["provider"],
        model=result["model"],
    )
    return result


def generate_estimation(transcription: str) -> dict:
    """Generate a software estimation from a meeting transcription using the configured LLM."""
    started = time.perf_counter()
    _last_attempt.set(None)
    _attempts.set([])
    settings = get_settings()
    messages = [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": normalize_transcription(transcription)},
    ]
    cache = get_cache()
    cache_key = (
        build_cache_key(messages, MAX_TOKENS, TEMPERATURE, settings.configured_models())
        if cache is not None
        else None
    )

    log.info(
        "generating_estimation",
        model_alias=MODEL_ALIAS,
        models=settings.configured_models(),
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        prompt=prompt_fingerprint(messages),
    )

    cache_lookup_ms: float | None = None
    if cache is not None and cache_key is not None:
        cache_started = time.perf_counter()
        cached = _cache_lookup(cache, cache_key)
        cache_lookup_ms = round((time.perf_counter() - cache_started) * 1000, 1)
        if cached is not None:
            return _cache_hit(cached, cache_key, started, cache_lookup_ms)

    semaphore = _get_semaphore()
    if not semaphore.acquire(blocking=False):
        log.warning("llm_capacity_exhausted", max_concurrency=settings.LLM_MAX_CONCURRENCY)
        raise LLMCapacityError("LLM concurrency limit reached")

    provider_started = time.perf_counter()
    try:
        response = _call_router(messages)
    except LLMServiceError as exc:
        _log_failure(
            exc,
            started,
            cache_lookup_ms=cache_lookup_ms,
            provider_ms=round((time.perf_counter() - provider_started) * 1000, 1),
        )
        raise
    finally:
        semaphore.release()

    provider_ms = round((time.perf_counter() - provider_started) * 1000, 1)
    reason = _finish_reason(response)
    complete = not _is_truncated(reason)
    result = _normalize_response(response, settings, reason)
    result["duration_ms"] = _elapsed_ms(started)
    if cache is not None and cache_key is not None and complete:
        _cache_store(cache, cache_key, result)

    log.info(
        "estimation_completed",
        outcome="success",
        duration_ms=result["duration_ms"],
        cache_hit=False,
        cache_key=short_cache_key(cache_key) if cache_key is not None else None,
        cost_avoided_usd=None,
        provider=result["provider"],
        model=result["model"],
        input_tokens=result["usage"]["input_tokens"],
        output_tokens=result["usage"]["output_tokens"],
        total_tokens=result["usage"]["total_tokens"],
        cost_usd=result["usage"]["cost_usd"],
        finish_reason=reason,
        complete=complete,
        cache_lookup_ms=cache_lookup_ms,
        provider_ms=provider_ms,
        **_route_fields(),
    )
    return result


def stream_error_code(exc: LLMServiceError) -> ErrorCode:
    """Map a normalized failure to the stable vocabulary used by SSE events."""
    if isinstance(exc, LLMTimeoutError):
        return "timeout"
    if isinstance(exc, LLMRateLimitError):
        return "rate_limit"
    if isinstance(exc, LLMCapacityError):
        return "capacity"
    if isinstance(exc, LLMConfigError):
        return "config"
    return "upstream"


def _call_router_stream(messages: list[dict[str, str]]) -> Any:
    """Ask the configured alias for a stream of completion chunks."""
    try:
        return _get_router().completion(
            model=MODEL_ALIAS,
            messages=messages,
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
            stream=True,
            stream_options={"include_usage": True},
        )
    except LLMServiceError:
        raise
    except Exception as exc:
        raise _translate_error(exc) from exc


def _stream_cost(usage: Any | None, model: str) -> float | None:
    """Return the cost reported with the stream, or compute it from usage."""
    if usage is None:
        return None
    reported = getattr(usage, "cost", None)
    if reported is not None:
        return round(float(reported), 8)
    completion = SimpleNamespace(
        model=model,
        usage=usage,
        choices=[SimpleNamespace(message=SimpleNamespace(content=""))],
    )
    return _completion_cost(completion)


def _stream_usage(usage: Any | None, model: str) -> dict[str, Any]:
    """Normalize the usage collected from the last stream chunk."""
    input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(
        getattr(usage, "total_tokens", 0) or (input_tokens + output_tokens)
    )
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cost_usd": _stream_cost(usage, model),
    }


def open_estimation_stream(
    messages: list[dict[str, str]],
    settings: Settings,
    cache: Cache | None,
    cache_key: str | None,
    semaphore: threading.BoundedSemaphore,
    request_id: str,
    cache_lookup_ms: float | None = None,
    started: float | None = None,
) -> Iterator[StreamEvent]:
    """Yield estimation fragments, then a terminal event, holding a concurrency slot.

    The caller acquires ``semaphore`` before starting the stream and this
    generator always releases it. Failures before the first fragment are raised
    so the HTTP layer can still choose a status code; failures afterwards become
    an ``ErrorEvent`` because the response headers are already committed.
    """
    started = started if started is not None else time.perf_counter()
    _last_attempt.set(None)
    _attempts.set([])
    deadline = time.monotonic() + settings.LLM_STREAM_MAX_DURATION_S
    emitted = False
    fragments: list[str] = []
    usage: Any | None = None
    answered_model: str | None = None
    finish_reason = UNKNOWN

    log.info(
        "generating_estimation_stream",
        model_alias=MODEL_ALIAS,
        models=settings.configured_models(),
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        prompt=prompt_fingerprint(messages),
    )

    provider_started = time.perf_counter()
    try:
        chunks = _call_router_stream(messages)
        for chunk in chunks:
            if time.monotonic() >= deadline:
                raise LLMTimeoutError("LLM streaming budget exceeded")

            chunk_usage = getattr(chunk, "usage", None)
            if chunk_usage is not None:
                usage = chunk_usage

            choices = getattr(chunk, "choices", None)
            choice = choices[0] if choices else None
            delta = getattr(choice, "delta", None) if choice is not None else None
            chunk_reason = getattr(choice, "finish_reason", None) if choice else None
            if chunk_reason:
                finish_reason = str(chunk_reason)
            content = getattr(delta, "content", None) if delta is not None else None
            if content:
                emitted = True
                fragments.append(content)
                yield DeltaEvent(content)

            chunk_model = getattr(chunk, "model", None)
            if chunk_model:
                answered_model = chunk_model

        provider_ms = round((time.perf_counter() - provider_started) * 1000, 1)
        estimation = "".join(fragments)
        model = answered_model or settings.LLM_MODEL
        provider = _resolve_provider(model, settings)
        usage_payload = _stream_usage(usage, model)
        complete = not _is_truncated(finish_reason)
        result = {
            "estimation": estimation,
            "model": model,
            "provider": provider,
            "usage": usage_payload,
            "cache_hit": False,
        }
        if cache is not None and cache_key is not None and complete:
            _cache_store(cache, cache_key, result)

        duration_ms = _elapsed_ms(started)
        log.info(
            "estimation_completed",
            outcome="success",
            duration_ms=duration_ms,
            cache_hit=False,
            cache_key=short_cache_key(cache_key) if cache_key is not None else None,
            cost_avoided_usd=None,
            provider=provider,
            model=model,
            input_tokens=usage_payload["input_tokens"],
            output_tokens=usage_payload["output_tokens"],
            total_tokens=usage_payload["total_tokens"],
            cost_usd=usage_payload["cost_usd"],
            finish_reason=finish_reason,
            complete=complete,
            cache_lookup_ms=cache_lookup_ms,
            provider_ms=provider_ms,
            **_route_fields(),
        )
        yield DoneEvent(
            StreamDone(
                model=model,
                provider=provider,
                usage=TokenUsage(**usage_payload),
                cache_hit=False,
                duration_ms=duration_ms,
            )
        )
    except LLMServiceError as exc:
        _log_failure(
            exc,
            started,
            cache_lookup_ms=cache_lookup_ms,
            provider_ms=round((time.perf_counter() - provider_started) * 1000, 1),
        )
        if not emitted:
            raise
        code = stream_error_code(exc)
        yield ErrorEvent(
            StreamError(
                code=code, detail=ERROR_DETAILS[code], request_id=request_id
            )
        )
    except Exception as exc:
        translated = _translate_error(exc)
        _log_failure(
            translated,
            started,
            cache_lookup_ms=cache_lookup_ms,
            provider_ms=round((time.perf_counter() - provider_started) * 1000, 1),
        )
        if not emitted:
            raise translated from exc
        code = stream_error_code(translated)
        yield ErrorEvent(
            StreamError(
                code=code, detail=ERROR_DETAILS[code], request_id=request_id
            )
        )
    finally:
        semaphore.release()
