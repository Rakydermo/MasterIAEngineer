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
from pydantic import ValidationError

from app.config import Settings, get_settings, split_model_id
from app.prompts.loader import DEFAULT_PROMPT_VERSION, render_estimation_prompt
from app.schemas.estimation import (
    RESULT_SCHEMA_VERSION,
    EstimationRequest,
    EstimationResult,
    EstimationTotalsError,
)
from app.schemas.stream import (
    DoneEvent,
    ErrorCode,
    ErrorEvent,
    StreamDone,
    StreamError,
    StreamEvent,
    error_detail,
)
from app.services.cache import (
    Cache,
    SemanticHit,
    SemanticLookup,
    build_bucket_key,
    get_cache,
    normalize_description,
    prompt_fingerprint,
    reset_cache_state,
    semantic_lookup,
    semantic_store,
)
from app.services.guardrails import (
    ACTION_ACCEPT,
    ACTION_REJECT,
    ACTION_RETRY,
    ModerationChecker,
    build_moderation_checker,
    guardrail_policy_version,
    log_guardrail_findings,
    validate_input,
    validate_output,
)

litellm.telemetry = False
litellm.suppress_debug_info = True
litellm.drop_params = True
litellm.enable_json_schema_validation = True

log = structlog.get_logger()

MODEL_ALIAS = "estimator"
MAX_TOKENS = 4000
TEMPERATURE = 0.0
UNKNOWN = "unknown"
TRUNCATION_FINISH_REASONS = frozenset({"length", "max_tokens"})

_state_lock = threading.Lock()
_router: Router | None = None
_semaphore: threading.BoundedSemaphore | None = None
_moderation_checker: ModerationChecker | None = None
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


class LLMInvalidOutputError(LLMServiceError):
    """The provider replied but the result failed local validation."""

    def __init__(
        self,
        message: str,
        *,
        cause: str = "schema",
        weeks_sum: int | None = None,
        total_weeks: int | None = None,
        phases_count: int | None = None,
        confidence_pct: int | None = None,
        marked: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.cause = cause
        self.weeks_sum = weeks_sum
        self.total_weeks = total_weeks
        self.phases_count = phases_count
        self.confidence_pct = confidence_pct
        self.marked = marked

    @staticmethod
    def from_validation_error(exc: ValidationError) -> "LLMInvalidOutputError":
        """Describe only field locations and error types, never the content."""
        errors = exc.errors()
        locations = []
        for error in errors:
            loc = ".".join(str(part) for part in error["loc"])
            # Model-level validators have no loc; their message is a static
            # string from our own validators, so it leaks no content.
            locations.append(f"{loc}:{error['type']}" if loc else error["msg"])
        diagnostics: dict[str, Any] = {}
        for error in errors:
            underlying = error.get("ctx", {}).get("error")
            if isinstance(underlying, EstimationTotalsError):
                diagnostics = {
                    "cause": underlying.cause,
                    "weeks_sum": underlying.weeks_sum,
                    "total_weeks": underlying.total_weeks,
                    "phases_count": underlying.phases_count,
                    "confidence_pct": underlying.confidence_pct,
                    "marked": underlying.marked,
                }
                break
        return LLMInvalidOutputError(
            f"invalid estimation output: {', '.join(locations)}", **diagnostics
        )


class LLMInputRejectedError(LLMServiceError):
    """The description was rejected by a semantic input guardrail."""

    def __init__(self, message: str, *, categories: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.categories = categories


def _messages_for(
    request: EstimationRequest, version: str = DEFAULT_PROMPT_VERSION
) -> list[dict[str, str]]:
    """Render the versioned prompt and normalize its user message for caching."""
    system, user = render_estimation_prompt(request, version)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": normalize_description(user)},
    ]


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


def _message_content(response: Any) -> str | None:
    """Read the text payload from a completion chunk or response."""
    choices = getattr(response, "choices", None)
    choice = choices[0] if choices else None
    message = getattr(choice, "message", None) if choice is not None else None
    delta = getattr(choice, "delta", None) if choice is not None else None
    holder = message if message is not None else delta
    return getattr(holder, "content", None) if holder is not None else None


def _validate_result(content: str | None) -> EstimationResult:
    """Validate the provider payload with the same model sent as the schema."""
    if not content:
        raise LLMInvalidOutputError("empty estimation output")
    try:
        return EstimationResult.model_validate_json(content)
    except ValidationError as exc:
        raise LLMInvalidOutputError.from_validation_error(exc) from exc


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
                for model in settings.configured_models():
                    if not litellm.supports_response_schema(model=model):
                        raise LLMConfigError(
                            f"structured output is not supported by deployment {model}"
                        )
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


def _get_moderation_checker(settings: Settings) -> ModerationChecker:
    """Return the process-wide moderation backend, built on first use."""
    global _moderation_checker
    if _moderation_checker is None:
        with _state_lock:
            if _moderation_checker is None:
                _moderation_checker = build_moderation_checker(settings)
    return _moderation_checker


def check_input_guardrails(request: EstimationRequest, settings: Settings) -> None:
    """Evaluate the description before prompt rendering and cache lookup."""
    verdict = validate_input(
        request.description, settings, _get_moderation_checker(settings)
    )
    decision = (
        "blocked"
        if verdict.blocked
        else ("log_only" if settings.GUARDRAILS_MODE == "log_only" else "accepted")
    )
    log_guardrail_findings(verdict.findings, phase="input", decision=decision)
    if verdict.blocked:
        raise LLMInputRejectedError(
            "input rejected by semantic guardrail",
            categories=verdict.blocking_categories,
        )


def check_output_guardrails(result: EstimationResult, settings: Settings):
    """Evaluate semantic content and log the decision without exposing it."""
    verdict = validate_output(result, settings)
    decision = {
        ACTION_ACCEPT: "accepted",
        ACTION_RETRY: "retry",
        ACTION_REJECT: "blocked",
    }[verdict.action]
    log_guardrail_findings(verdict.findings, phase="output", decision=decision)
    return verdict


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
    """Drop the cached Router, semaphore and moderation backend (tests and reloads)."""
    global _router, _semaphore, _moderation_checker
    with _state_lock:
        _router = None
        _semaphore = None
        _moderation_checker = None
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
            response_format=EstimationResult,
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
    response: Any,
    settings: Settings,
    finish_reason: str,
    prompt_version: str,
    result: EstimationResult,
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
        result_schema_version=RESULT_SCHEMA_VERSION,
    )

    payload = {
        "result": result.model_dump(),
        "model": model,
        "provider": provider,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "cost_usd": cost,
        },
        "cache_hit": False,
        "prompt_version": prompt_version,
        "result_schema_version": RESULT_SCHEMA_VERSION,
    }
    return payload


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


def _log_invalid_output_retry(
    exc: LLMInvalidOutputError, attempt: int, total_attempts: int
) -> None:
    """Log a validation retry with cause and numbers; never rejected content."""
    log.warning(
        "llm_invalid_output_retry",
        attempt=attempt + 1,
        max_attempts=total_attempts,
        error=str(exc),
        result_schema_version=RESULT_SCHEMA_VERSION,
        cause=exc.cause,
        weeks_sum=exc.weeks_sum,
        total_weeks=exc.total_weeks,
        phases_count=exc.phases_count,
        confidence_pct=exc.confidence_pct,
        marked=exc.marked,
    )


def _elapsed_ms(started: float | None) -> float | None:
    """Return elapsed milliseconds, or None when timing is unavailable."""
    if started is None:
        return None
    try:
        return round((time.perf_counter() - started) * 1000, 1)
    except Exception:  # pragma: no cover - perf_counter does not normally fail
        return None


def _serves_hit(hit: SemanticHit | None, settings: Settings) -> bool:
    """Only ``enforce`` serves a hit; ``log_only`` observes it and calls the provider."""
    return hit is not None and settings.SEMANTIC_CACHE_MODE == "enforce"


def _log_observed_hit(
    hit: SemanticHit, bucket: str, lookup: SemanticLookup, started: float
) -> None:
    """Record a hit that is not served, so the threshold can be calibrated."""
    log.info(
        "semantic_cache_hit_observed",
        outcome="log_only",
        bucket=bucket,
        similarity=round(hit.score, 6),
        neighbor_id=hit.neighbor_id,
        mode="log_only",
        duration_ms=_elapsed_ms(started),
        embedding_ms=lookup.embedding_ms,
        cache_lookup_ms=lookup.lookup_ms,
    )


def _cache_hit(
    hit: SemanticHit,
    bucket: str,
    started: float,
    lookup: SemanticLookup,
) -> dict[str, Any]:
    """Build the service contract for a semantically cached response."""
    cached = hit.payload
    result_schema_version = cached.get("result_schema_version", RESULT_SCHEMA_VERSION)
    result = {
        "result": cached["result"],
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
        "prompt_version": cached.get("prompt_version", DEFAULT_PROMPT_VERSION),
        "result_schema_version": result_schema_version,
    }
    log.info(
        "estimation_completed",
        outcome="cache_hit",
        duration_ms=result["duration_ms"],
        cache_hit=True,
        bucket=bucket,
        similarity=round(hit.score, 6),
        neighbor_id=hit.neighbor_id,
        cost_avoided_usd=cached.get("usage", {}).get("cost_usd"),
        embedding_ms=lookup.embedding_ms,
        cache_lookup_ms=lookup.lookup_ms,
        provider=result["provider"],
        model=result["model"],
        prompt_version=result["prompt_version"],
        result_schema_version=result_schema_version,
    )
    return result


def generate_estimation(
    request: EstimationRequest, version: str = DEFAULT_PROMPT_VERSION
) -> dict:
    """Generate a software estimation from a typed request using the configured LLM."""
    started = time.perf_counter()
    _last_attempt.set(None)
    _attempts.set([])
    settings = get_settings()
    check_input_guardrails(request, settings)
    messages = _messages_for(request, version)
    cache = get_cache()
    bucket = (
        build_bucket_key(
            request,
            MAX_TOKENS,
            TEMPERATURE,
            settings.configured_models(),
            version,
            settings,
            result_schema_version=RESULT_SCHEMA_VERSION,
            response_format="estimation_result",
            guardrail_policy_version=guardrail_policy_version(settings, version),
        )
        if cache is not None
        else None
    )
    lookup = (
        semantic_lookup(cache, request.description, bucket) if bucket is not None else None
    )

    log.info(
        "generating_estimation",
        model_alias=MODEL_ALIAS,
        models=settings.configured_models(),
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        prompt=prompt_fingerprint(messages, version),
        result_schema_version=RESULT_SCHEMA_VERSION,
        bucket=bucket,
        semantic_cache_mode=settings.SEMANTIC_CACHE_MODE,
    )

    if lookup is not None and lookup.hit is not None:
        if _serves_hit(lookup.hit, settings):
            return _cache_hit(lookup.hit, bucket, started, lookup)
        _log_observed_hit(lookup.hit, bucket, lookup, started)

    cache_lookup_ms = lookup.lookup_ms if lookup is not None else None
    semaphore = _get_semaphore()
    if not semaphore.acquire(blocking=False):
        log.warning("llm_capacity_exhausted", max_concurrency=settings.LLM_MAX_CONCURRENCY)
        raise LLMCapacityError("LLM concurrency limit reached")

    provider_started = time.perf_counter()
    total_attempts = settings.LLM_STRUCTURED_MAX_RETRIES + 1
    try:
        for attempt in range(total_attempts):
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
            reason = _finish_reason(response)
            try:
                validated = _validate_result(_message_content(response))
            except LLMInvalidOutputError as exc:
                if attempt + 1 < total_attempts:
                    _log_invalid_output_retry(exc, attempt, total_attempts)
                    continue
                _log_failure(
                    exc,
                    started,
                    cache_lookup_ms=cache_lookup_ms,
                    provider_ms=round((time.perf_counter() - provider_started) * 1000, 1),
                )
                raise
            verdict = check_output_guardrails(validated, settings)
            if verdict.action != ACTION_ACCEPT:
                semantic_exc = LLMInvalidOutputError(
                    "invalid estimation output: semantic guardrail",
                    cause="semantic_guardrail",
                )
                if verdict.action == ACTION_RETRY and attempt + 1 < total_attempts:
                    _log_invalid_output_retry(semantic_exc, attempt, total_attempts)
                    continue
                _log_failure(
                    semantic_exc,
                    started,
                    cache_lookup_ms=cache_lookup_ms,
                    provider_ms=round((time.perf_counter() - provider_started) * 1000, 1),
                )
                raise semantic_exc
            break
    finally:
        semaphore.release()

    provider_ms = round((time.perf_counter() - provider_started) * 1000, 1)
    complete = not _is_truncated(reason)
    result = _normalize_response(response, settings, reason, version, validated)
    if cache is not None and bucket is not None and complete:
        semantic_store(
            cache,
            request.description,
            bucket,
            result,
            lookup.vector if lookup is not None else None,
        )
    result["duration_ms"] = _elapsed_ms(started)

    log.info(
        "estimation_completed",
        outcome="success",
        duration_ms=result["duration_ms"],
        cache_hit=False,
        bucket=bucket,
        cost_avoided_usd=None,
        provider=result["provider"],
        model=result["model"],
        prompt_version=version,
        result_schema_version=RESULT_SCHEMA_VERSION,
        structured_attempts=attempt + 1,
        input_tokens=result["usage"]["input_tokens"],
        output_tokens=result["usage"]["output_tokens"],
        total_tokens=result["usage"]["total_tokens"],
        cost_usd=result["usage"]["cost_usd"],
        finish_reason=reason,
        complete=complete,
        embedding_ms=lookup.embedding_ms if lookup is not None else None,
        cache_lookup_ms=cache_lookup_ms,
        provider_ms=provider_ms,
        **_route_fields(),
    )
    return result


def error_detail_for(exc: LLMServiceError, code: ErrorCode) -> str:
    """Expose guardrail categories in the detail, never the rejected content."""
    categories = exc.categories if isinstance(exc, LLMInputRejectedError) else ()
    return error_detail(code, categories=categories)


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
    if isinstance(exc, LLMInvalidOutputError):
        return "invalid_output"
    if isinstance(exc, LLMInputRejectedError):
        return "input_rejected"
    return "upstream"


def _call_router_stream(messages: list[dict[str, str]]) -> Any:
    """Ask the configured alias for a stream of completion chunks."""
    try:
        return _get_router().completion(
            model=MODEL_ALIAS,
            messages=messages,
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
            response_format=EstimationResult,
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
    bucket: str | None,
    semaphore: threading.BoundedSemaphore,
    request_id: str,
    description: str | None = None,
    vector: list[float] | None = None,
    cache_lookup_ms: float | None = None,
    embedding_ms: float | None = None,
    started: float | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> Iterator[StreamEvent]:
    """Accumulate a structured result, validate it, then emit a terminal event.

    No partial fragments are yielded: a JSON object is only useful once it is
    complete. The caller resolves the semantic lookup and acquires ``semaphore``
    before starting the generator; this generator always releases it.
    """
    started = started if started is not None else time.perf_counter()
    _last_attempt.set(None)
    _attempts.set([])
    deadline = time.monotonic() + settings.LLM_STREAM_MAX_DURATION_S
    emitted = False
    provider_started = time.perf_counter()

    log.info(
        "generating_estimation_stream",
        model_alias=MODEL_ALIAS,
        models=settings.configured_models(),
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        prompt=prompt_fingerprint(messages, prompt_version),
        result_schema_version=RESULT_SCHEMA_VERSION,
        bucket=bucket,
        semantic_cache_mode=settings.SEMANTIC_CACHE_MODE,
    )

    try:
        total_attempts = settings.LLM_STRUCTURED_MAX_RETRIES + 1
        for attempt in range(total_attempts):
            fragments: list[str] = []
            usage: Any | None = None
            answered_model: str | None = None
            finish_reason = UNKNOWN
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
                    fragments.append(content)

                chunk_model = getattr(chunk, "model", None)
                if chunk_model:
                    answered_model = chunk_model

            try:
                validated = _validate_result("".join(fragments))
            except LLMInvalidOutputError as exc:
                if attempt + 1 < total_attempts:
                    _log_invalid_output_retry(exc, attempt, total_attempts)
                    continue
                raise
            verdict = check_output_guardrails(validated, settings)
            if verdict.action != ACTION_ACCEPT:
                semantic_exc = LLMInvalidOutputError(
                    "invalid estimation output: semantic guardrail",
                    cause="semantic_guardrail",
                )
                if verdict.action == ACTION_RETRY and attempt + 1 < total_attempts:
                    _log_invalid_output_retry(semantic_exc, attempt, total_attempts)
                    continue
                raise semantic_exc
            emitted = True
            break

        provider_ms = round((time.perf_counter() - provider_started) * 1000, 1)
        model = answered_model or settings.LLM_MODEL
        provider = _resolve_provider(model, settings)
        usage_payload = _stream_usage(usage, model)
        complete = not _is_truncated(finish_reason)
        result = {
            "result": validated.model_dump(),
            "model": model,
            "provider": provider,
            "usage": usage_payload,
            "cache_hit": False,
            "prompt_version": prompt_version,
            "result_schema_version": RESULT_SCHEMA_VERSION,
        }
        if cache is not None and bucket is not None and complete and description is not None:
            semantic_store(cache, description, bucket, result, vector)

        log.info(
            "estimation_completed",
            outcome="success",
            duration_ms=_elapsed_ms(started),
            cache_hit=False,
            bucket=bucket,
            cost_avoided_usd=None,
            provider=provider,
            model=model,
            prompt_version=prompt_version,
            result_schema_version=RESULT_SCHEMA_VERSION,
            structured_attempts=attempt + 1,
            input_tokens=usage_payload["input_tokens"],
            output_tokens=usage_payload["output_tokens"],
            total_tokens=usage_payload["total_tokens"],
            cost_usd=usage_payload["cost_usd"],
            finish_reason=finish_reason,
            complete=complete,
            embedding_ms=embedding_ms,
            cache_lookup_ms=cache_lookup_ms,
            provider_ms=provider_ms,
            **_route_fields(),
        )
        yield DoneEvent(StreamDone(result=validated, prompt_version=prompt_version))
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
                code=code,
                detail=error_detail_for(exc, code),
                request_id=request_id,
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
                code=code,
                detail=error_detail_for(translated, code),
                request_id=request_id,
            )
        )
    finally:
        semaphore.release()
