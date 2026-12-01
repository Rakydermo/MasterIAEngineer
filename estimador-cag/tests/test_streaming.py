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
from app.schemas.stream import (
    ERROR_DETAILS,
    DeltaEvent,
    DoneEvent,
    ErrorEvent,
)
from app.services import llm_service
from app.services.cache import InMemoryCache, build_cache_key, normalize_transcription

TRANSCRIPTION = "x" * 60
MESSAGES = [{"role": "system", "content": "prompt"}, {"role": "user", "content": TRANSCRIPTION}]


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
    finish_reason: str | None = None,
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


def held_semaphore() -> threading.BoundedSemaphore:
    semaphore = threading.BoundedSemaphore(1)
    semaphore.acquire()
    return semaphore


def collect(monkeypatch, fake, settings=None, cache=None, cache_key=None):
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    semaphore = held_semaphore()
    events = list(
        llm_service.open_estimation_stream(
            MESSAGES,
            settings or make_settings(),
            cache,
            cache_key,
            semaphore,
            "request-id",
        )
    )
    return events, semaphore


@pytest.mark.parametrize(
    "factory, code",
    [
        (lambda: llm_service.LLMTimeoutError("slow"), "timeout"),
        (lambda: llm_service.LLMRateLimitError("429"), "rate_limit"),
        (lambda: llm_service.LLMCapacityError("full"), "capacity"),
        (lambda: llm_service.LLMUpstreamError("down"), "upstream"),
        (lambda: llm_service.LLMConfigError("401"), "config"),
    ],
)
def test_event_detail_matches_http_detail(monkeypatch, factory, code) -> None:
    def _boom(transcription: str) -> dict:
        raise factory()

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _boom)

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json={"transcription": TRANSCRIPTION})

    assert response.json()["detail"] == ERROR_DETAILS[code]


def test_chunks_are_yielded_in_order_through_the_alias(monkeypatch) -> None:
    fake = ChunkRouter([make_chunk("## "), make_chunk("Título"), make_chunk("\ntexto")])

    events, semaphore = collect(monkeypatch, fake)

    assert [event.text for event in events if isinstance(event, DeltaEvent)] == [
        "## ",
        "Título",
        "\ntexto",
    ]
    assert fake.calls[0]["model"] == "estimator"
    assert fake.calls[0]["stream"] is True
    assert "provider" not in fake.calls[0]
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_done_event_normalizes_usage_and_cost(monkeypatch) -> None:
    usage = SimpleNamespace(
        prompt_tokens=3, completion_tokens=5, total_tokens=8, cost=0.00123456789
    )
    fake = ChunkRouter([make_chunk("## Estimación", usage=usage)])

    events, _ = collect(monkeypatch, fake)
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert done.result.model == "claude-haiku-4-5"
    assert done.result.provider == "anthropic"
    assert done.result.cache_hit is False
    assert done.result.usage.model_dump() == {
        "input_tokens": 3,
        "output_tokens": 5,
        "total_tokens": 8,
        "cost_usd": 0.00123457,
    }


def test_done_event_allows_unknown_cost(monkeypatch) -> None:
    usage = SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8)
    fake = ChunkRouter([make_chunk("texto", usage=usage)])
    monkeypatch.setattr(llm_service.litellm, "completion_cost", lambda **_: None)

    events, _ = collect(monkeypatch, fake)
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert done.result.usage.cost_usd is None


def test_wall_clock_budget_aborts_before_first_fragment(monkeypatch) -> None:
    fake = ChunkRouter([make_chunk("texto")])
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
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


def test_wall_clock_budget_aborts_after_a_fragment(monkeypatch) -> None:
    fake = ChunkRouter([make_chunk("uno"), make_chunk("dos")])
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    monkeypatch.setattr(llm_service.time, "monotonic", iter([0, 0, 11]).__next__)

    events, _ = collect(monkeypatch, fake)

    assert [event.text for event in events if isinstance(event, DeltaEvent)] == ["uno"]
    error = next(event for event in events if isinstance(event, ErrorEvent))
    assert error.error.code == "timeout"


def test_failover_before_first_fragment_uses_the_secondary(monkeypatch) -> None:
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
                "mock_response": "secondary text",
            },
        },
    ]
    router = Router(
        model_list=deployments,
        num_retries=0,
        cache_responses=False,
    )
    settings = make_settings(
        LLM_FALLBACK_MODEL="openai/gpt-4o-mini", OPENAI_API_KEY="test"
    )
    events, _ = collect(monkeypatch, router, settings)

    assert any(isinstance(event, DeltaEvent) for event in events)
    done = next(event for event in events if isinstance(event, DoneEvent))
    assert done.result.provider == "openai"


def test_no_failover_after_the_first_fragment(monkeypatch) -> None:
    error = llm_service.LLMUpstreamError("SECRET-MARKER org_abc")
    fake = ChunkRouter([make_chunk("texto parcial")], error=error, error_at=1)

    events, _ = collect(monkeypatch, fake)

    assert len(fake.calls) == 1
    assert [event.text for event in events if isinstance(event, DeltaEvent)] == [
        "texto parcial"
    ]
    error_event = next(event for event in events if isinstance(event, ErrorEvent))
    assert error_event.error.code == "upstream"
    assert "SECRET-MARKER" not in error_event.error.detail
    assert not any(isinstance(event, DoneEvent) for event in events)


def test_slot_is_released_on_success_error_and_disconnect(monkeypatch) -> None:
    success = ChunkRouter([make_chunk("ok")])
    _, semaphore = collect(monkeypatch, success)
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()

    failure = ChunkRouter(
        [make_chunk("parcial")],
        error=llm_service.LLMUpstreamError("down"),
        error_at=1,
    )
    monkeypatch.setattr(llm_service, "_get_router", lambda: failure)
    semaphore = held_semaphore()
    stream = llm_service.open_estimation_stream(
        MESSAGES, make_settings(), None, None, semaphore, "request-id"
    )
    list(stream)
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()

    disconnected = ChunkRouter([make_chunk("uno"), make_chunk("dos")])
    monkeypatch.setattr(llm_service, "_get_router", lambda: disconnected)
    semaphore = held_semaphore()
    stream = llm_service.open_estimation_stream(
        MESSAGES, make_settings(), None, None, semaphore, "request-id"
    )
    next(stream)
    stream.close()
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_partial_text_is_never_cached(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings()
    key = build_cache_key(
        MESSAGES,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
    )
    fake = ChunkRouter(
        [make_chunk("parcial")],
        error=llm_service.LLMUpstreamError("down"),
        error_at=1,
    )

    collect(monkeypatch, fake, settings, cache, key)

    assert cache.get(key) is None


def test_completed_stream_is_cached(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings()
    key = build_cache_key(
        MESSAGES,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
    )
    fake = ChunkRouter([make_chunk("## Estimación completa")])

    collect(monkeypatch, fake, settings, cache, key)

    assert cache.get(key)["estimation"] == "## Estimación completa"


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
    fake = ChunkRouter([make_chunk("no debería llegar")])
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": "corta"}
        )

    assert response.status_code == 422
    assert response.headers.get("x-request-id")
    assert fake.calls == []


def test_stream_rejects_exhausted_capacity_before_opening_the_stream(monkeypatch) -> None:
    semaphore = held_semaphore()
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: semaphore
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == 503
    assert response.headers.get("retry-after") == "5"
    assert response.headers.get("x-request-id")
    assert not response.text.startswith("event:")


def test_stream_returns_meta_delta_and_done_in_order(monkeypatch) -> None:
    semaphore = threading.BoundedSemaphore(1)
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: semaphore
    )
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: ChunkRouter([make_chunk("## "), make_chunk("Estimación")]),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response.text)
    assert [event["event"] for event in events] == [
        "meta",
        "delta",
        "delta",
        "done",
    ]
    assert json.loads(events[0]["data"]) == {"cache_hit": False}
    assert [event["data"] for event in events[1:3]] == ["## ", "Estimación"]
    done = json.loads(events[3]["data"])
    assert done["usage"]["input_tokens"] == 0
    assert done["cache_hit"] is False
    assert isinstance(done["duration_ms"], float) and done["duration_ms"] >= 0
    assert "id:" not in response.text and "retry:" not in response.text
    assert semaphore.acquire(blocking=False) is True
    semaphore.release()


def test_stream_maps_provider_failure_before_first_event_to_http(monkeypatch) -> None:
    class FailingRouter:
        def completion(self, **kwargs):
            raise llm_service.LLMTimeoutError("SECRET slow")

    monkeypatch.setattr(llm_service, "_get_router", lambda: FailingRouter())

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == 504
    assert response.headers.get("x-request-id")
    assert "SECRET" not in response.text


def test_stream_maps_provider_failure_after_first_event_to_event(monkeypatch) -> None:
    semaphore = threading.BoundedSemaphore(1)
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: semaphore
    )
    monkeypatch.setattr(
        llm_service,
        "_get_router",
        lambda: ChunkRouter(
            [make_chunk("parcial")],
            error=llm_service.LLMUpstreamError("SECRET-MARKER org_abc"),
            error_at=1,
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == 200
    events = parse_events(response.text)
    assert [event["event"] for event in events] == ["meta", "delta", "error"]
    error = json.loads(events[2]["data"])
    assert error["code"] == "upstream"
    assert error["detail"] == ERROR_DETAILS["upstream"]
    assert error["request_id"] == response.headers["x-request-id"]
    assert "SECRET-MARKER" not in response.text
    assert "org_abc" not in response.text


def test_cache_hit_streams_one_delta_and_releases_no_capacity(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = get_settings()
    messages = [
        {"role": "system", "content": llm_service.build_system_prompt()},
        {"role": "user", "content": normalize_transcription(TRANSCRIPTION)},
    ]
    key = build_cache_key(
        messages,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
    )
    cache.set(
        key,
        {
            "estimation": "## Estimación cacheada",
            "model": "claude-haiku-4-5",
            "provider": "anthropic",
            "usage": {
                "input_tokens": 10,
                "output_tokens": 20,
                "total_tokens": 30,
                "cost_usd": 0.001,
            },
        },
    )
    monkeypatch.setattr("app.routers.estimations.get_cache", lambda: cache)
    semaphore = held_semaphore()
    monkeypatch.setattr(
        "app.routers.estimations._get_semaphore", lambda: semaphore
    )
    fake = ChunkRouter([make_chunk("no debería llamarse")])
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
        )

    events = parse_events(response.text)
    assert [event["event"] for event in events] == ["meta", "delta", "done"]
    assert json.loads(events[0]["data"])["cache_hit"] is True
    assert events[1]["data"] == "## Estimación cacheada"
    done = json.loads(events[2]["data"])
    assert done["cache_hit"] is True
    assert isinstance(done["duration_ms"], float) and done["duration_ms"] >= 0
    assert done["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
    }
    assert fake.calls == []
    assert not semaphore.acquire(blocking=False)


def test_stream_logs_parameters_and_prompt_fingerprint(monkeypatch) -> None:
    fake = ChunkRouter([make_chunk("texto")])

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        collect(monkeypatch, fake)

    started = next(
        event for event in logs if event["event"] == "generating_estimation_stream"
    )
    assert started["model_alias"] == "estimator"
    assert started["max_tokens"] == 4000
    assert started["temperature"] == 0.0
    assert started["prompt"]["message_roles"] == ["system", "user"]
    assert started["prompt"]["prompt_version"] == 1


@pytest.mark.parametrize("reason, complete", [("stop", True), ("length", False)])
def test_stream_finish_reason_controls_caching(monkeypatch, reason, complete) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = make_settings()
    key = build_cache_key(
        MESSAGES, llm_service.MAX_TOKENS, llm_service.TEMPERATURE,
        settings.configured_models(),
    )
    fake = ChunkRouter([make_chunk("texto", finish_reason=reason)])

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        collect(monkeypatch, fake, settings, cache, key)

    completed = next(event for event in logs if event["event"] == "estimation_completed")
    assert completed["finish_reason"] == reason
    assert completed["complete"] is complete
    assert (cache.get(key) is not None) is complete


def test_request_id_reaches_attempt_callback_during_sse(monkeypatch) -> None:
    deployments = [
        {
            "model_name": llm_service.MODEL_ALIAS,
            "litellm_params": {
                "model": "anthropic/claude-haiku-4-5",
                "api_key": "test",
                "order": 1,
                "mock_response": "## Estimación",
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
            response = client.post(
                "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
            )

    attempts = [event for event in logs if event["event"] == "llm_attempt_started"]
    assert attempts
    assert all(
        event["request_id"] == response.headers["x-request-id"] for event in attempts
    )
    completed = next(event for event in logs if event["event"] == "request_completed")
    assert completed["status_code"] == 200
    assert completed["request_id"] == response.headers["x-request-id"]


def test_stream_cache_hit_logs_lookup_latency_without_provider_phase(monkeypatch) -> None:
    cache = InMemoryCache(ttl_s=60)
    settings = get_settings()
    messages = [
        {"role": "system", "content": llm_service.build_system_prompt()},
        {"role": "user", "content": normalize_transcription(TRANSCRIPTION)},
    ]
    key = build_cache_key(
        messages, llm_service.MAX_TOKENS, llm_service.TEMPERATURE,
        settings.configured_models(),
    )
    cache.set(
        key,
        {
            "estimation": "## Cacheada",
            "model": "claude-haiku-4-5",
            "provider": "anthropic",
            "usage": {
                "input_tokens": 1,
                "output_tokens": 2,
                "total_tokens": 3,
                "cost_usd": 0.1,
            },
        },
    )
    monkeypatch.setattr("app.routers.estimations.get_cache", lambda: cache)
    monkeypatch.setattr(llm_service, "_get_router", lambda: ChunkRouter([]))

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post(
                "/api/v1/estimate/stream", json={"transcription": TRANSCRIPTION}
            )

    assert response.status_code == 200
    hit = next(event for event in logs if event["event"] == "estimation_completed")
    assert hit["cache_lookup_ms"] is not None
    assert "provider_ms" not in hit
