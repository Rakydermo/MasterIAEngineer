"""Duration reporting is optional in the contract and measured by the service."""

import threading
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.schemas.stream import DoneEvent
from app.services import llm_service
from app.services.cache import InMemoryCache, build_cache_key

TRANSCRIPTION = "x" * 60


class FakeRouter:
    def __init__(self, response) -> None:
        self.response = response
        self.calls: list[dict] = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def _response() -> SimpleNamespace:
    return SimpleNamespace(
        model="claude-haiku-4-5",
        choices=[SimpleNamespace(message=SimpleNamespace(content="## Estimación"))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8),
    )


def _messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": llm_service.build_system_prompt()},
        {"role": "user", "content": TRANSCRIPTION},
    ]


def test_generate_reports_duration_without_storing_it_in_the_cache(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "_get_router", lambda: FakeRouter(_response()))
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.001
    )
    cache = InMemoryCache(ttl_s=60)
    monkeypatch.setattr(llm_service, "get_cache", lambda: cache)

    result = llm_service.generate_estimation(TRANSCRIPTION)
    key = build_cache_key(
        _messages(),
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        get_settings().configured_models(),
    )
    entry = cache.get(key)

    assert isinstance(result["duration_ms"], float)
    assert result["duration_ms"] >= 0
    assert entry is not None
    assert "duration_ms" not in entry


def test_json_response_exposes_duration(monkeypatch) -> None:
    result = {
        "estimation": "## Estimación",
        "model": "test-model",
        "provider": "anthropic",
        "usage": {
            "input_tokens": 3,
            "output_tokens": 5,
            "total_tokens": 8,
            "cost_usd": None,
        },
        "cache_hit": False,
        "duration_ms": 12.5,
    }
    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", lambda _: result
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json={"transcription": TRANSCRIPTION})

    assert response.status_code == 200
    assert response.json()["duration_ms"] == 12.5


def test_stream_done_reports_duration(monkeypatch) -> None:
    class ChunkRouter:
        def completion(self, **kwargs):
            usage = SimpleNamespace(
                prompt_tokens=3, completion_tokens=5, total_tokens=8
            )
            return iter(
                [
                    SimpleNamespace(
                        model="claude-haiku-4-5",
                        choices=[
                            SimpleNamespace(
                                delta=SimpleNamespace(content="## Estimación"),
                                finish_reason=None,
                            )
                        ],
                        usage=usage,
                    )
                ]
            )

    monkeypatch.setattr(llm_service, "_get_router", lambda: ChunkRouter())
    semaphore = threading.BoundedSemaphore(1)
    semaphore.acquire()
    events = list(
        llm_service.open_estimation_stream(
            _messages(),
            get_settings(),
            None,
            None,
            semaphore,
            "request-id",
        )
    )
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert isinstance(done.result.duration_ms, float)
    assert done.result.duration_ms >= 0


def test_duration_can_be_unavailable_without_failing(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "_get_router", lambda: FakeRouter(_response()))
    monkeypatch.setattr(llm_service, "_elapsed_ms", lambda started: None)

    result = llm_service.generate_estimation(TRANSCRIPTION)

    assert result["estimation"] == "## Estimación"
    assert result["duration_ms"] is None
