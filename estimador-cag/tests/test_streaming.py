import json
import threading
from types import SimpleNamespace

import pytest
import structlog
from fastapi.testclient import TestClient
from litellm import Router
from structlog.testing import capture_logs

from app.config import Settings, get_settings
from app.main import app
from app.prompts.loader import DEFAULT_PROMPT_VERSION
from app.schemas.stream import ERROR_DETAILS, DoneEvent
from app.services import llm_service
from app.services.cache import InMemoryCache, build_bucket_key
from tests.helpers import (
    DESCRIPTION,
    VALID_RESULT,
    VALID_RESULT_JSON,
    enable_semantic_cache,
    fake_embed,
    make_payload,
    make_request,
)

REQUEST = make_request()
PAYLOAD = make_payload()
MESSAGES = [{"role": "system", "content": "prompt"}, {"role": "user", "content": "x" * 60}]


def make_settings(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "ANTHROPIC_API_KEY": "test",
        "LLM_STREAM_MAX_DURATION_S": 10,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_chunk(
    content: str | None = None,
    model: str = "claude-haiku-4-5",
    usage: object | None = None,
    finish_reason: str | None = "stop",
) -> SimpleNamespace:
    return SimpleNamespace(
        model=model,
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(content=content), finish_reason=finish_reason
            )
        ],
        usage=usage,
    )


class ChunkRouter:
    def __init__(self, chunks, error=None, error_at=None) -> None:
        self.chunks = chunks
        self.error = error
        self.error_at = error_at
        self.calls: list[dict] = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)

        def generate():
            for index, chunk in enumerate(self.chunks):
                if self.error is not None and self.error_at == index:
                    raise self.error
                yield chunk
            if self.error is not None and self.error_at == len(self.chunks):
                raise self.error

        return generate()


def valid_router(**kwargs) -> ChunkRouter:
    usage = SimpleNamespace(
        prompt_tokens=3, completion_tokens=5, total_tokens=8, cost=0.00123456789
    )
    return ChunkRouter([make_chunk(VALID_RESULT_JSON, usage=usage)], **kwargs)


def held_semaphore() -> threading.BoundedSemaphore:
    semaphore = threading.BoundedSemaphore(1)
    semaphore.acquire()
    return semaphore


def collect(monkeypatch, fake, settings=None, cache=None, bucket=None, description=DESCRIPTION):
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    semaphore = held_semaphore()
    events = list(
        llm_service.open_estimation_stream(
            MESSAGES,
            settings or make_settings(),
            cache,
            bucket,
            semaphore,
            "request-id",
            description=description,
        )
    )
    return events, semaphore


def bucket_for(settings, description=DESCRIPTION) -> str:
    return build_bucket_key(
        make_request(description=description),
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
        DEFAULT_PROMPT_VERSION,
        settings,
    )


@pytest.mark.parametrize(
    "factory, code",
    [
        (lambda: llm_service.LLMTimeoutError("slow"), "timeout"),
        (lambda: llm_service.LLMRateLimitError("429"), "rate_limit"),
        (lambda: llm_service.LLMCapacityError("full"), "capacity"),
        (lambda: llm_service.LLMUpstreamError("down"), "upstream"),
        (lambda: llm_service.LLMConfigError("401"), "config"),
        (lambda: llm_service.LLMInvalidOutputError("invalid output"), "invalid_output"),
    ],
)
def test_event_detail_matches_http_detail(monkeypatch, factory, code) -> None:
    def _boom(request) -> dict:
        raise factory()

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _boom)

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json=PAYLOAD)

    assert response.json()["detail"] == ERROR_DETAILS[code]


def test_done_event_exposes_only_result_and_prompt_version(monkeypatch) -> None:
    events, _ = collect(monkeypatch, valid_router())
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert done.result.model_dump(mode="json") == {
        "result": VALID_RESULT,
        "prompt_version": DEFAULT_PROMPT_VERSION,
    }
    assert not any(not isinstance(event, DoneEvent) for event in events)


def test_done_event_is_independent_of_cost(monkeypatch) -> None:
    usage = SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8)
    events, _ = collect(monkeypatch, ChunkRouter([make_chunk(VALID_RESULT_JSON, usage=usage)]))
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert done.result.prompt_version == DEFAULT_PROMPT_VERSION
    assert "cost" not in done.result.model_dump()


def test_response_format_goes_through_the_alias(monkeypatch) -> None:
    fake = valid_router()
    collect(monkeypatch, fake)

    assert fake.calls[0]["model"] == "estimator"
    assert fake.calls[0]["stream"] is True
    assert fake.calls[0]["response_format"] is llm_service.EstimationResult
    assert "provider" not in fake.calls[0]


def test_wall_clock_budget_aborts_before_first_event(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "_get_router", lambda: valid_router())
    monkeypatch.setattr(llm_service.time, "monotonic", iter([0, 11]).__next__)

    with pytest.raises(llm_service.LLMTimeoutError):
        list(
            llm_service.open_estimation_stream(
                MESSAGES,
                make_settings(),
                None,
                None,
                held_semaphore(),
                "request-id",
            )
        )


def test_failover_before_first_event_uses_the_secondary(monkeypatch) -> None:
    deployments = [
        {
            "model_name": llm_service.MODEL_ALIAS,
            "litellm_params": {
                "model": "anthropic/claude-haiku-4-5",
                "api_key": "test",
                "order": 1,
                "mock_response": Exception("primary down"),
            },
        },
        {
            "model_name": llm_service.MODEL_ALIAS,
            "litellm_params": {
                "model": "openai/gpt-4o-mini",
                "api_key": "test",
                "order": 2,
                "mock_response": VALID_RESULT_JSON,
            },
        },
    ]
    router = Router(model_list=deployments, num_retries=0, cache_responses=False)
    settings = make_settings(
        LLM_FALLBACK_MODEL="openai/gpt-4o-mini", OPENAI_API_KEY="test"
    )
    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        events, _ = collect(monkeypatch, router, settings)

    done = next(event for event in events if isinstance(event, DoneEvent))
    assert done.result.result.model_dump(mode="json") == VALID_RESULT
    assert any(
        event["event"] == "llm_attempt_started"
        and event["provider"] == "openai"
        for event in logs
    )


def test_invalid_output_is_retried_a_bounded_number_of_times(monkeypatch) -> None:
    fake = ChunkRouter([make_chunk("not json")])
    settings = make_settings(LLM_STRUCTURED_MAX_RETRIES=1)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        with pytest.raises(llm_service.LLMInvalidOutputError):
            collect(monkeypatch, fake, settings)

    assert len(fake.calls) == 2
    assert fake.calls[0] == fake.calls[1]
    retries = [event for event in logs if event["event"] == "llm_invalid_output_retry"]
    assert len(retries) == 1
    assert retries[0]["attempt"] == 1
    assert retries[0]["max_attempts"] == 2
    assert "not json" not in retries[0]["error"]
    assert retries[0]["cause"] == "schema"
    assert retries[0]["weeks_sum"] is None
    assert retries[0]["total_weeks"] is None
    assert retries[0]["phases_count"] is None
    assert retries[0]["confidence_pct"] is None
    assert retries[0]["marked"] is None


def test_stream_invalid_output_retry_logs_cause_without_content(monkeypatch) -> None:
    invalid = json.loads(json.dumps(VALID_RESULT))
    invalid["summary"] = "SECRETO-STREAM"
    invalid["total_cost_eur"] = 20000
    fake = ChunkRouter([make_chunk(json.dumps(invalid))])
    settings = make_settings(LLM_STRUCTURED_MAX_RETRIES=1)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        with pytest.raises(llm_service.LLMInvalidOutputError):
            collect(monkeypatch, fake, settings)

    retries = [event for event in logs if event["event"] == "llm_invalid_output_retry"]
    assert len(retries) == 1
    assert retries[0]["cause"] == "cost_sum"
    assert retries[0]["weeks_sum"] == 10
    assert retries[0]["total_weeks"] == 10
    assert retries[0]["phases_count"] == 2
    assert retries[0]["confidence_pct"] == 80
    assert retries[0]["marked"] is False
    assert "SECRETO-STREAM" not in str(retries[0])
    assert "Design" not in str(retries[0])
    assert "Build" not in str(retries[0])
    assert DESCRIPTION not in str(retries[0])
    assert fake.calls[0]["messages"] == fake.calls[1]["messages"]


def test_slot_is_released_on_success_error_and_disconnect(monkeypatch) -> None:
    _, semaphore = collect(monkeypatch, valid_router())
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()

    failure = ChunkRouter(
        [make_chunk(VALID_RESULT_JSON)],
        error=llm_service.LLMUpstreamError("down"),
        error_at=1,
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: failure)
    semaphore = held_semaphore()
    with pytest.raises(llm_service.LLMUpstreamError):
        list(
            llm_service.open_estimation_stream(
                MESSAGES, make_settings(), None, None, semaphore, "request-id"
            )
        )
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()

    monkeypatch.setattr(llm_service, "_get_router", lambda: valid_router())
    semaphore = held_semaphore()
    stream = llm_service.open_estimation_stream(
        MESSAGES, make_settings(), None, None, semaphore, "request-id"
    )
    next(stream)
    stream.close()
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_invalid_result_is_never_cached(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings(LLM_STRUCTURED_MAX_RETRIES=0)
    bucket = bucket_for(settings)
    fake = ChunkRouter([make_chunk("not json")])

    with pytest.raises(llm_service.LLMInvalidOutputError):
        collect(monkeypatch, fake, settings, cache, bucket)

    assert cache.lookup(DESCRIPTION, bucket, fake_embed(DESCRIPTION)) is None


def test_completed_stream_is_cached(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings()
    bucket = bucket_for(settings)

    collect(monkeypatch, valid_router(), settings, cache, bucket)

    hit = cache.lookup(DESCRIPTION, bucket, fake_embed(DESCRIPTION))
    assert hit is not None
    assert hit.payload["result"] == VALID_RESULT


def parse_events(text: str) -> list[dict[str, str]]:
    events: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in text.splitlines():
        if not line:
            if current:
                events.append(current)
                current = {}
        elif line.startswith("event: "):
            current["event"] = line[len("event: ") :]
        elif line.startswith("data: "):
            current["data"] = line[len("data: ") :]
    if current:
        events.append(current)
    return events


def test_stream_rejects_invalid_transcription_before_opening_the_stream(monkeypatch) -> None:
    fake = valid_router()
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json=make_payload(description="corta")
        )

    assert response.status_code == 422
    assert response.headers.get("x-request-id")
    assert fake.calls == []


def test_stream_rejects_exhausted_capacity_before_opening_the_stream(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: held_semaphore()
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    assert response.status_code == 503
    assert response.headers.get("retry-after") == "5"
    assert not response.text.startswith("event:")


def test_stream_returns_meta_and_done_in_order(monkeypatch) -> None:
    semaphore = threading.BoundedSemaphore(1)
    monkeypatch.setattr("app.routers.estimations._get_semaphore", lambda: semaphore)
    monkeypatch.setattr(llm_service, "_get_router", lambda: valid_router())

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response.text)
    assert [event["event"] for event in events] == ["meta", "done"]
    assert json.loads(events[0]["data"]) == {"cache_hit": False}
    assert json.loads(events[1]["data"]) == {
        "result": VALID_RESULT,
        "prompt_version": DEFAULT_PROMPT_VERSION,
    }
    assert "id:" not in response.text and "retry:" not in response.text
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_stream_maps_provider_failure_before_first_event_to_http(monkeypatch) -> None:
    class FailingRouter:
        def completion(self, **kwargs):
            raise llm_service.LLMTimeoutError("SECRET slow")

    monkeypatch.setattr(llm_service, "_get_router", lambda: FailingRouter())

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    assert response.status_code == 504
    assert "SECRET" not in response.text


def test_stream_maps_invalid_output_before_first_event_to_http(monkeypatch) -> None:
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: ChunkRouter([make_chunk("not json")])
    )
    monkeypatch.setattr("app.routers.estimations.get_settings", lambda: make_settings())

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail == ERROR_DETAILS["invalid_output"]
    assert "vuelve a intentarlo" in detail
    assert "request_id" in detail
    assert "not json" not in response.text


def test_invalid_output_detail_is_identical_in_http_and_sse(monkeypatch) -> None:
    def _fail(request) -> dict:
        raise llm_service.LLMInvalidOutputError("detalle rechazado SECRETO")

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fail)
    monkeypatch.setattr(
        llm_service, "_get_router", lambda: ChunkRouter([make_chunk("not json")])
    )
    monkeypatch.setattr("app.routers.estimations.get_settings", lambda: make_settings())

    with TestClient(app) as client:
        json_response = client.post("/api/v1/estimate", json=PAYLOAD)
        sse_response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    detail = ERROR_DETAILS["invalid_output"]
    assert json_response.status_code == 502
    assert sse_response.status_code == 502
    assert json_response.json()["detail"] == detail
    assert sse_response.json()["detail"] == detail
    assert "vuelve a intentarlo" in detail
    assert "request_id" in detail
    assert "SECRETO" not in sse_response.text
    assert "not json" not in sse_response.text


def test_cache_hit_streams_meta_and_done_without_provider(monkeypatch) -> None:
    cache = enable_semantic_cache(monkeypatch)
    bucket = bucket_for(get_settings())
    cache.store(
        DESCRIPTION,
        bucket,
        {
            "result": VALID_RESULT,
            "model": "claude-haiku-4-5",
            "provider": "anthropic",
            "usage": {
                "input_tokens": 10,
                "output_tokens": 20,
                "total_tokens": 30,
                "cost_usd": 0.001,
            },
            "prompt_version": "v2",
        },
        fake_embed(DESCRIPTION),
    )
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: held_semaphore()
    )
    fake = valid_router()
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    events = parse_events(response.text)
    assert [event["event"] for event in events] == ["meta", "done"]
    assert json.loads(events[0]["data"])["cache_hit"] is True
    assert json.loads(events[1]["data"])["result"] == VALID_RESULT
    assert json.loads(events[1]["data"])["prompt_version"] == "v2"
    assert fake.calls == []


def test_stream_logs_parameters_and_prompt_fingerprint(monkeypatch) -> None:
    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        collect(monkeypatch, valid_router())

    started = next(
        event for event in logs if event["event"] == "generating_estimation_stream"
    )
    assert started["model_alias"] == "estimator"
    assert started["max_tokens"] == 4000
    assert started["temperature"] == 0.0
    assert started["prompt"]["message_roles"] == ["system", "user"]
    assert started["prompt"]["prompt_version"] == DEFAULT_PROMPT_VERSION
    assert started["prompt"]["result_schema_version"] == "v1"


@pytest.mark.parametrize("reason, complete", [("stop", True), ("length", False)])
def test_stream_finish_reason_controls_caching(monkeypatch, reason, complete) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings()
    bucket = bucket_for(settings)
    usage = SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8)
    fake = ChunkRouter([make_chunk(VALID_RESULT_JSON, usage=usage, finish_reason=reason)])

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        collect(monkeypatch, fake, settings, cache, bucket)

    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["finish_reason"] == reason
    assert completed["complete"] is complete
    assert completed["result_schema_version"] == "v1"
    hit = cache.lookup(DESCRIPTION, bucket, fake_embed(DESCRIPTION))
    assert (hit is not None) is complete


def test_invalid_stream_logs_only_validation_locations(monkeypatch) -> None:
    invalid = json.loads(json.dumps(VALID_RESULT))
    invalid["summary"] = "SECRETO"
    invalid["total_duration_weeks"] = 999
    fake = ChunkRouter([make_chunk(json.dumps(invalid))])

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        with pytest.raises(llm_service.LLMInvalidOutputError):
            collect(monkeypatch, fake, make_settings(LLM_STRUCTURED_MAX_RETRIES=0))

    assert "SECRETO" not in str(logs)


def test_request_id_reaches_attempt_callback_during_sse(monkeypatch) -> None:
    deployments = [
        {
            "model_name": llm_service.MODEL_ALIAS,
            "litellm_params": {
                "model": "anthropic/claude-haiku-4-5",
                "api_key": "test",
                "order": 1,
                "mock_response": VALID_RESULT_JSON,
            },
        }
    ]
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: Router(model_list=deployments, num_retries=0, cache_responses=False),
    )

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    attempts = [event for event in logs if event["event"] == "llm_attempt_started"]
    assert attempts
    assert all(
        event["request_id"] == response.headers["x-request-id"] for event in attempts
    )
    completed = next(event for event in logs if event["event"] == "request_completed")
    assert completed["status_code"] == 200


def test_stream_cache_hit_logs_lookup_latency_without_provider_phase(monkeypatch) -> None:
    cache = enable_semantic_cache(monkeypatch)
    bucket = bucket_for(get_settings())
    cache.store(
        DESCRIPTION,
        bucket,
        {
            "result": VALID_RESULT,
            "model": "claude-haiku-4-5",
            "provider": "anthropic",
            "usage": {
                "input_tokens": 1,
                "output_tokens": 2,
                "total_tokens": 3,
                "cost_usd": 0.1,
            },
            "prompt_version": "v2",
        },
        fake_embed(DESCRIPTION),
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: valid_router())

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post("/api/v1/estimate/stream", json=PAYLOAD)

    assert response.status_code == 200
    hit = next(event for event in logs if event["event"] == "estimation_completed")
    assert hit["cache_lookup_ms"] is not None
    assert hit["prompt_version"] == "v2"
    assert "provider_ms" not in hit


def test_description_is_not_logged_during_streaming(monkeypatch) -> None:
    marker = "MARCADOR-SSE-98765"
    monkeypatch.setattr(llm_service, "_get_router", lambda: valid_router())

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        collect(monkeypatch, valid_router(), settings=make_settings())

    assert DESCRIPTION not in str(logs)
    assert marker not in str(logs)
