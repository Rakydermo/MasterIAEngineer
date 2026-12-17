import json
import threading
from types import SimpleNamespace

import httpx
import litellm
import pytest
import structlog
from structlog.testing import capture_logs

from app.config import Settings, get_settings
from app.prompts.loader import DEFAULT_PROMPT_VERSION
from app.schemas.estimation import EstimationResult
from app.services import llm_service
from app.services.cache import build_bucket_key, prompt_fingerprint
from app.services.llm_service import (
    LLMCapacityError,
    LLMConfigError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUpstreamError,
    reset_llm_state,
)
from tests.helpers import (
    DESCRIPTION,
    VALID_RESULT,
    VALID_RESULT_JSON,
    enable_semantic_cache,
    fake_embed,
    make_request,
)

REQUEST = make_request()


class FakeRouter:
    """Minimal stand-in for ``litellm.Router`` that records the call."""

    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict] = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


def make_response(
    model: str = "claude-haiku-4-5",
    content: str = VALID_RESULT_JSON,
    prompt_tokens: int = 10,
    completion_tokens: int = 20,
    finish_reason: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        model=model,
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content), finish_reason=finish_reason
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def make_settings(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "LLM_FALLBACK_MODEL": "openai/gpt-4o-mini",
        "ANTHROPIC_API_KEY": "anthropic-key",
        "OPENAI_API_KEY": "openai-key",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture(autouse=True)
def reset_state():
    reset_llm_state()
    yield
    reset_llm_state()


def test_model_list_is_built_from_settings() -> None:
    deployments = llm_service._build_model_list(make_settings())

    assert [item["model_name"] for item in deployments] == ["estimator", "estimator"]
    params = [item["litellm_params"] for item in deployments]
    assert [item["model"] for item in params] == [
        "anthropic/claude-haiku-4-5",
        "openai/gpt-4o-mini",
    ]
    assert [item["order"] for item in params] == [1, 2]
    assert [item["api_key"] for item in params] == ["anthropic-key", "openai-key"]
    assert all(isinstance(item["timeout"], httpx.Timeout) for item in params)
    assert params[0]["timeout"].read == 120


def test_router_is_a_singleton() -> None:
    first = llm_service._get_router()
    second = llm_service._get_router()

    assert first is second
    assert first.settings().cache_responses is False
    deployments = first.registry().all()
    assert [item["litellm_params"]["model"] for item in deployments] == [
        "anthropic/claude-haiku-4-5"
    ]


class SequenceRouter:
    """Return a different response per call, to exercise validation retries."""

    def __init__(self, responses) -> None:
        self.responses = responses
        self.calls: list[dict] = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses[len(self.calls) - 1]


def test_invalid_output_retry_is_logged_without_content(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "get_settings", lambda: make_settings(LLM_STRUCTURED_MAX_RETRIES=1)
    )
    invalid = json.loads(json.dumps(VALID_RESULT))
    invalid["summary"] = "SECRETO-RETRY"
    invalid["total_duration_weeks"] = 999
    fake = SequenceRouter(
        [make_response(content=json.dumps(invalid)), make_response()]
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        result = llm_service.generate_estimation(REQUEST)

    assert result["result"] == VALID_RESULT
    assert len(fake.calls) == 2
    retries = [event for event in logs if event["event"] == "llm_invalid_output_retry"]
    assert len(retries) == 1
    assert retries[0]["attempt"] == 1
    assert retries[0]["max_attempts"] == 2
    assert retries[0]["result_schema_version"] == "v1"
    assert "total_duration_weeks" in retries[0]["error"]
    assert retries[0]["cause"] == "weeks_sum"
    assert retries[0]["weeks_sum"] == 10
    assert retries[0]["total_weeks"] == 999
    assert retries[0]["phases_count"] == 2
    assert retries[0]["confidence_pct"] == 80
    assert retries[0]["marked"] is False
    assert fake.calls[0]["messages"] == fake.calls[1]["messages"]
    assert prompt_fingerprint(
        fake.calls[0]["messages"], DEFAULT_PROMPT_VERSION
    ) == prompt_fingerprint(fake.calls[1]["messages"], DEFAULT_PROMPT_VERSION)
    assert DESCRIPTION not in str(retries[0])
    assert "SECRETO-RETRY" not in str(retries[0])
    assert "Design" not in str(retries[0])
    assert "Build" not in str(retries[0])
    completed = next(
        event for event in logs if event["event"] == "estimation_completed"
    )
    assert completed["outcome"] == "success"
    assert completed["structured_attempts"] == 2
    assert "SECRETO-RETRY" not in str(logs)


def test_startup_builds_the_router_eagerly(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    calls: list[int] = []

    def _fake_get_router() -> object:
        calls.append(1)
        return object()

    monkeypatch.setattr(llm_service, "_get_router", _fake_get_router)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert calls == [1]


def test_startup_fails_when_a_deployment_lacks_structured_output(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    def _boom() -> object:
        raise LLMConfigError("structured output is not supported by deployment x/y")

    monkeypatch.setattr(llm_service, "_get_router", _boom)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        with pytest.raises(LLMConfigError):
            with TestClient(app):
                pass

    failed = [event for event in logs if event["event"] == "llm_router_startup_failed"]
    assert len(failed) == 1
    assert failed[0]["error_type"] == "LLMConfigError"
    assert "structured output is not supported" in failed[0]["error"]


def test_router_falls_back_to_the_secondary_deployment(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "get_settings", lambda: make_settings())
    deployments = llm_service._build_model_list(make_settings())
    deployments[0]["litellm_params"]["mock_response"] = Exception("primary down")
    deployments[1]["litellm_params"]["mock_response"] = VALID_RESULT_JSON
    router = llm_service.Router(
        model_list=deployments, num_retries=0, cache_responses=False
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: router)

    result = llm_service.generate_estimation(REQUEST)

    assert result["result"] == VALID_RESULT
    assert result["model"] == "gpt-4o-mini"
    assert result["provider"] == "openai"


def test_litellm_noise_and_telemetry_are_disabled() -> None:
    assert litellm.telemetry is False
    assert litellm.suppress_debug_info is True
    assert litellm.drop_params is True
    assert litellm.enable_json_schema_validation is True


def test_generate_estimation_uses_the_logical_model(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    result = llm_service.generate_estimation(REQUEST)

    assert len(fake.calls) == 1
    assert fake.calls[0]["model"] == "estimator"
    messages = fake.calls[0]["messages"]
    assert messages[0]["role"] == "system"
    assert "senior software consultant" in messages[0]["content"]
    assert messages[1] == llm_service._messages_for(REQUEST)[1]
    assert result["result"] == VALID_RESULT


def test_primary_response_resolves_its_provider(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: FakeRouter(response=make_response())
    )
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.00011000000000000001
    )

    result = llm_service.generate_estimation(REQUEST)

    assert result["model"] == "claude-haiku-4-5"
    assert result["provider"] == "anthropic"
    assert result["usage"] == {
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "cost_usd": 0.00011,
    }


def test_unknown_cost_is_exposed_as_null(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: FakeRouter(response=make_response())
    )
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: None
    )

    result = llm_service.generate_estimation(REQUEST)

    assert result["usage"]["cost_usd"] is None


def test_secondary_response_resolves_its_provider(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "get_settings", lambda: make_settings())
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(response=make_response(model="gpt-4o-mini")),
    )

    result = llm_service.generate_estimation(REQUEST)

    assert result["model"] == "gpt-4o-mini"
    assert result["provider"] == "openai"


def test_dated_snapshot_resolves_its_provider(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "get_settings", lambda: make_settings())
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(response=make_response(model="gpt-4o-mini-2024-07-18")),
    )

    result = llm_service.generate_estimation(REQUEST)

    assert result["model"] == "gpt-4o-mini-2024-07-18"
    assert result["provider"] == "openai"


def test_unknown_model_falls_back_to_the_primary_provider(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(response=make_response(model="mystery-model")),
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        result = llm_service.generate_estimation(REQUEST)

    assert result["provider"] == "anthropic"
    assert any(event["event"] == "llm_provider_unresolved" for event in logs)


def test_success_log_carries_consumption_and_cost(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: FakeRouter(response=make_response())
    )
    monkeypatch.setattr(
        llm_service.litellm,
        "completion_cost",
        lambda completion_response: 0.00042,
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    completed = next(event for event in logs if event["event"] == "estimation_completed")
    for key in (
        "duration_ms",
        "outcome",
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "cost_usd",
    ):
        assert key in completed, key
    assert completed["outcome"] == "success"
    assert completed["prompt_version"] == DEFAULT_PROMPT_VERSION
    assert completed["result_schema_version"] == "v1"
    assert completed["cost_usd"] == pytest.approx(0.00042)


def test_unknown_cost_does_not_fail_the_request(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: FakeRouter(response=make_response())
    )
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: None
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        result = llm_service.generate_estimation(REQUEST)

    assert result["result"] == VALID_RESULT
    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["cost_usd"] is None


def test_capacity_exhaustion_rejects_without_calling_the_provider(monkeypatch) -> None:
    semaphore = threading.BoundedSemaphore(1)
    semaphore.acquire()
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_semaphore", lambda: semaphore)
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with pytest.raises(LLMCapacityError):
        llm_service.generate_estimation(REQUEST)

    assert fake.calls == []


def test_hole_is_released_after_a_failure(monkeypatch) -> None:
    semaphore = threading.BoundedSemaphore(1)
    monkeypatch.setattr(llm_service, "_get_semaphore", lambda: semaphore)
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(error=litellm.Timeout("slow", "claude-haiku-4-5", "anthropic")),
    )

    with pytest.raises(LLMTimeoutError):
        llm_service.generate_estimation(REQUEST)

    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_failure_is_logged_with_full_detail(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(error=LLMUpstreamError("provider said SECRET-MARKER")),
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        with pytest.raises(LLMUpstreamError):
            llm_service.generate_estimation(REQUEST)

    failed = next(event for event in logs if event["event"] == "estimation_failed")
    assert "SECRET-MARKER" in failed["error"]
    assert failed["provider"] == "unknown"
    assert failed["model"] == "unknown"
    assert failed["deployment"] == "unknown"
    assert failed["outcome"] == "error:LLMUpstreamError"


@pytest.mark.parametrize(
    "error, expected",
    [
        (litellm.Timeout("slow", "m", "anthropic"), LLMTimeoutError),
        (httpx.ReadTimeout("slow"), LLMTimeoutError),
        (litellm.RateLimitError("429", "anthropic", "m"), LLMRateLimitError),
        (litellm.InternalServerError("500", "anthropic", "m"), LLMUpstreamError),
        (
            litellm.APIConnectionError(message="down", llm_provider="anthropic", model="m"),
            LLMUpstreamError,
        ),
        (litellm.AuthenticationError("401", "anthropic", "m"), LLMConfigError),
        (ValueError("unexpected"), LLMUpstreamError),
    ],
)
def test_error_translation(error: Exception, expected: type[Exception]) -> None:
    translated = llm_service._translate_error(error)

    assert isinstance(translated, expected)


def test_timeout_is_translated_before_upstream(monkeypatch) -> None:
    """``litellm.Timeout`` subclasses ``APIConnectionError``: order matters."""
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: FakeRouter(error=litellm.Timeout("slow", "m", "anthropic")),
    )

    with pytest.raises(LLMTimeoutError):
        llm_service.generate_estimation(REQUEST)


class BrokenCache:
    """Cache that fails on every operation, to exercise the fail-open path."""

    def lookup(self, description, bucket, vector=None):
        raise ConnectionError("cache down")

    def store(self, description, bucket, payload, vector=None) -> None:
        raise ConnectionError("cache down")


def _enable_cache(monkeypatch, ttl_s: int = 60, mode: str = "enforce"):
    return enable_semantic_cache(monkeypatch, mode=mode, ttl_s=ttl_s)


def test_provider_call_pins_temperature(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    llm_service.generate_estimation(REQUEST)

    assert fake.calls[0]["max_tokens"] == 4000
    assert fake.calls[0]["temperature"] == 0.0
    assert fake.calls[0]["response_format"] is EstimationResult


def test_second_identical_request_is_served_from_cache(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.00042
    )
    fake = FakeRouter(response=make_response(content=VALID_RESULT_JSON))
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    _enable_cache(monkeypatch)

    first = llm_service.generate_estimation(REQUEST)
    second = llm_service.generate_estimation(REQUEST)

    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert second["result"] == VALID_RESULT
    assert second["model"] == first["model"]
    assert second["provider"] == first["provider"]
    assert second["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
    }
    assert len(fake.calls) == 1


def test_whitespace_only_differences_are_a_hit(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    _enable_cache(monkeypatch)

    llm_service.generate_estimation(
        make_request(description=" Reunión   de   equipo sobre   la app ")
    )
    second = llm_service.generate_estimation(
        make_request(description="Reunión de equipo sobre la app")
    )

    assert second["cache_hit"] is True
    assert len(fake.calls) == 1


def test_different_transcriptions_are_a_miss(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    _enable_cache(monkeypatch)

    first = llm_service.generate_estimation(
        make_request(description="proyecto de inventario " + DESCRIPTION)
    )
    second = llm_service.generate_estimation(
        make_request(description="proyecto inmobiliario " + DESCRIPTION)
    )

    assert first["cache_hit"] is False
    assert second["cache_hit"] is False
    assert len(fake.calls) == 2


def test_cache_hit_does_not_consume_provider_capacity(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    _enable_cache(monkeypatch)
    llm_service.generate_estimation(REQUEST)

    semaphore = threading.BoundedSemaphore(1)
    semaphore.acquire()
    monkeypatch.setattr(llm_service, "_get_semaphore", lambda: semaphore)
    try:
        result = llm_service.generate_estimation(REQUEST)
    finally:
        semaphore.release()

    assert result["cache_hit"] is True
    assert len(fake.calls) == 1


def test_cache_failure_falls_back_to_the_provider(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    monkeypatch.setattr(llm_service, "get_cache", lambda: BrokenCache())

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        result = llm_service.generate_estimation(REQUEST)

    assert result["cache_hit"] is False
    assert len(fake.calls) == 1
    operations = [
        event["operation"]
        for event in logs
        if event["event"] == "cache_unavailable"
    ]
    assert operations == ["lookup", "store"]


def test_cache_logs_carry_hit_marker_key_and_saved_cost(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.00042
    )
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    _enable_cache(monkeypatch)
    llm_service.generate_estimation(REQUEST)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    hit = next(event for event in logs if event["event"] == "estimation_completed")
    assert hit["cache_hit"] is True
    assert hit["prompt_version"] == DEFAULT_PROMPT_VERSION
    assert hit["result_schema_version"] == "v1"
    assert len(hit["bucket"]) == 64
    assert hit["similarity"] == pytest.approx(1.0)
    assert len(hit["neighbor_id"]) == 12
    assert hit["embedding_ms"] is not None
    assert hit["cost_avoided_usd"] == pytest.approx(0.00042)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as miss_logs:
        llm_service.generate_estimation(
            make_request(description="otra descripción distinta " + DESCRIPTION)
        )

    miss = next(
        event
        for event in miss_logs
        if event["event"] == "estimation_completed"
    )
    assert miss["cache_hit"] is False


def test_generating_estimation_logs_parameters_and_prompt_fingerprint(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    started = next(event for event in logs if event["event"] == "generating_estimation")
    assert started["model_alias"] == "estimator"
    assert started["max_tokens"] == 4000
    assert started["temperature"] == 0.0
    assert started["models"] == ["anthropic/claude-haiku-4-5"]
    fingerprint = started["prompt"]
    assert fingerprint["message_roles"] == ["system", "user"]
    assert fingerprint["message_lengths"][1] == len(
        llm_service._messages_for(REQUEST)[1]["content"]
    )
    assert len(fingerprint["prompt_sha256"]) == 64
    assert fingerprint["prompt_version"] == DEFAULT_PROMPT_VERSION
    assert fingerprint["result_schema_version"] == "v1"


def test_logs_never_contain_literal_transcription_or_estimation(monkeypatch) -> None:
    marker = "MARCADOR-UNICO-98765"
    fake = FakeRouter(
        response=make_response(
            content=json.dumps({**VALID_RESULT, "summary": f"Estimación {marker}"})
        )
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(
            make_request(description=f"  reunion   {marker}  ")
        )

    assert marker not in str(logs)


@pytest.mark.parametrize(
    "reason, complete, expected",
    [("stop", True, "stop"), ("length", False, "length"), (None, True, "unknown")],
)
def test_finish_reason_is_logged_and_truncation_controls_cache(
    monkeypatch, reason, complete, expected
) -> None:
    cache = _enable_cache(monkeypatch)
    fake = FakeRouter(response=make_response(finish_reason=reason))
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["finish_reason"] == expected
    assert completed["complete"] is complete
    settings = get_settings()
    bucket = build_bucket_key(
        REQUEST,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
        DEFAULT_PROMPT_VERSION,
        settings,
    )
    stored = cache.lookup(REQUEST.description, bucket, fake_embed(REQUEST.description))
    assert (stored is not None) is complete


def test_truncated_response_is_not_reused_from_cache(monkeypatch) -> None:
    _enable_cache(monkeypatch)
    fake = FakeRouter(response=make_response(finish_reason="length"))
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    llm_service.generate_estimation(REQUEST)
    llm_service.generate_estimation(REQUEST)

    assert len(fake.calls) == 2


def test_completion_logs_phase_latencies(monkeypatch) -> None:
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["cache_lookup_ms"] is None
    assert isinstance(completed["provider_ms"], float)
    assert isinstance(completed["duration_ms"], float)


def test_cache_hit_logs_cache_latency_but_no_provider_latency(monkeypatch) -> None:
    _enable_cache(monkeypatch)
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    llm_service.generate_estimation(REQUEST)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    hit = next(event for event in logs if event["event"] == "estimation_completed")
    assert hit["cache_lookup_ms"] is not None
    assert hit["embedding_ms"] is not None
    assert "provider_ms" not in hit


def _failing_and_recovering_router(settings: Settings) -> object:
    deployments = llm_service._build_model_list(settings)
    deployments[0]["litellm_params"]["mock_response"] = Exception("primary down")
    deployments[1]["litellm_params"]["mock_response"] = VALID_RESULT_JSON
    return llm_service.Router(
        model_list=deployments,
        num_retries=settings.LLM_MAX_RETRIES,
        cache_responses=False,
    )


def test_fallback_attempts_are_logged_with_the_real_deployment(monkeypatch) -> None:
    settings = make_settings()
    monkeypatch.setattr(llm_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: _failing_and_recovering_router(settings)
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        result = llm_service.generate_estimation(REQUEST)

    attempts = [event for event in logs if event["event"] == "llm_attempt_started"]
    assert [item["deployment"] for item in attempts] == [
        "anthropic/claude-haiku-4-5",
        "openai/gpt-4o-mini",
    ]
    assert [item["provider"] for item in attempts] == ["anthropic", "openai"]
    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["fallback"] is True
    assert completed["attempt_provider"] == "openai"
    assert result["provider"] == "openai"


def test_retry_count_is_logged(monkeypatch) -> None:
    settings = make_settings(LLM_MAX_RETRIES=1)
    monkeypatch.setattr(llm_service, "get_settings", lambda: settings)
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: _failing_and_recovering_router(settings)
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        llm_service.generate_estimation(REQUEST)

    attempts = [event for event in logs if event["event"] == "llm_attempt_started"]
    assert any(item["retries"] == 1 for item in attempts)
    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["retries"] == 1


def test_failure_attributes_the_real_secondary_deployment(monkeypatch) -> None:
    settings = make_settings()
    monkeypatch.setattr(llm_service, "get_settings", lambda: settings)
    deployments = llm_service._build_model_list(settings)
    deployments[0]["litellm_params"]["mock_response"] = Exception("primary down")
    deployments[1]["litellm_params"]["mock_response"] = Exception("secondary down")
    router = llm_service.Router(
        model_list=deployments, num_retries=0, cache_responses=False
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: router)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        with pytest.raises(llm_service.LLMServiceError):
            llm_service.generate_estimation(REQUEST)

    failed = next(event for event in logs if event["event"] == "estimation_failed")
    assert failed["provider"] == "openai"
    assert failed["model"] == "gpt-4o-mini"
    assert failed["deployment"] == "openai/gpt-4o-mini"


def test_log_only_observes_the_hit_but_always_calls_the_provider(monkeypatch) -> None:
    _enable_cache(monkeypatch, mode="log_only")
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        llm_service.generate_estimation(REQUEST)
        result = llm_service.generate_estimation(REQUEST)

    assert result["cache_hit"] is False
    assert len(fake.calls) == 2
    observed = [event for event in logs if event["event"] == "semantic_cache_hit_observed"]
    assert len(observed) == 1
    assert observed[0]["mode"] == "log_only"
    assert observed[0]["similarity"] == pytest.approx(1.0)
    assert observed[0]["bucket"] and observed[0]["neighbor_id"]
    assert DESCRIPTION not in str(observed[0])
    assert VALID_RESULT["summary"] not in str(observed[0])


def test_enforce_hit_bypasses_provider_and_keeps_stored_versions(monkeypatch) -> None:
    cache = _enable_cache(monkeypatch)
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    first = llm_service.generate_estimation(REQUEST)
    assert first["cache_hit"] is False

    settings = llm_service.get_settings()
    bucket = build_bucket_key(
        REQUEST,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
        DEFAULT_PROMPT_VERSION,
        settings,
    )
    stored = dict(
        cache.lookup(
            REQUEST.description, bucket, fake_embed(REQUEST.description)
        ).payload
    )
    stored["prompt_version"] = "v0-almacenada"
    stored["result_schema_version"] = "v0"
    cache.store(REQUEST.description, bucket, stored, fake_embed(REQUEST.description))

    second = llm_service.generate_estimation(REQUEST)

    assert second["cache_hit"] is True
    assert second["prompt_version"] == "v0-almacenada"
    assert second["result_schema_version"] == "v0"
    assert len(fake.calls) == 1


def _raise(failure: Exception):
    def _fail(text: str) -> list[float]:
        raise failure

    return _fail


@pytest.mark.parametrize("failure", [TimeoutError("slow"), ConnectionError("down")])
def test_embedding_failure_degrades_to_miss(monkeypatch, failure) -> None:
    from app.services import cache as cache_module

    _enable_cache(monkeypatch)
    monkeypatch.setattr(cache_module, "embed_description", _raise(failure))
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        result = llm_service.generate_estimation(REQUEST)

    assert result["result"] == VALID_RESULT
    assert result["cache_hit"] is False
    assert len(fake.calls) == 1
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "embed"
        for event in logs
    )


@pytest.mark.parametrize("failure", [TimeoutError("slow"), ConnectionError("down")])
def test_embedding_failure_still_returns_200_and_warns(monkeypatch, failure) -> None:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import cache as cache_module
    from tests.helpers import make_payload

    _enable_cache(monkeypatch)
    monkeypatch.setattr(cache_module, "embed_description", _raise(failure))
    fake = FakeRouter(response=make_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with TestClient(app) as client:
        with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
            response = client.post("/api/v1/estimate", json=make_payload())

    assert response.status_code == 200
    assert response.json() == {
        "result": VALID_RESULT,
        "prompt_version": DEFAULT_PROMPT_VERSION,
    }
    assert len(fake.calls) == 1
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "embed"
        for event in logs
    )


def test_cache_backend_down_still_returns_200(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.helpers import make_payload

    monkeypatch.setattr(llm_service, "get_cache", lambda: BrokenCache())
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: FakeRouter(response=make_response())
    )

    with TestClient(app) as client:
        with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
            response = client.post("/api/v1/estimate", json=make_payload())

    assert response.status_code == 200
    assert any(event["event"] == "cache_unavailable" for event in logs)
