"""Duration stays internal; the HTTP contract exposes only result and prompt version."""

import threading
from types import SimpleNamespace

from app.config import get_settings
from app.prompts.loader import DEFAULT_PROMPT_VERSION
from app.schemas.stream import DoneEvent
from app.services import llm_service
from app.services.cache import InMemoryCache, build_bucket_key
from tests.helpers import VALID_RESULT, VALID_RESULT_JSON, fake_embed, make_request

REQUEST = make_request()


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
        choices=[SimpleNamespace(message=SimpleNamespace(content=VALID_RESULT_JSON))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8),
    )


def test_generate_reports_duration_without_storing_it_in_the_cache(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "_get_router", lambda: FakeRouter(_response()))
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.001
    )
    cache = InMemoryCache(ttl_s=60)
    monkeypatch.setattr(llm_service, "get_cache", lambda: cache)

    result = llm_service.generate_estimation(REQUEST)
    settings = get_settings()
    bucket = build_bucket_key(
        REQUEST,
        llm_service.MAX_TOKENS,
        llm_service.TEMPERATURE,
        settings.configured_models(),
        DEFAULT_PROMPT_VERSION,
        settings,
    )
    hit = cache.lookup(REQUEST.description, bucket, fake_embed(REQUEST.description))

    assert isinstance(result["duration_ms"], float)
    assert result["duration_ms"] >= 0
    assert hit is not None
    assert "duration_ms" not in hit.payload


def test_stream_done_carries_result_and_prompt_version(monkeypatch) -> None:
    class ChunkRouter:
        def completion(self, **kwargs):
            usage = SimpleNamespace(prompt_tokens=3, completion_tokens=5, total_tokens=8)
            return iter(
                [
                    SimpleNamespace(
                        model="claude-haiku-4-5",
                        choices=[
                            SimpleNamespace(
                                delta=SimpleNamespace(content=VALID_RESULT_JSON),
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
            llm_service._messages_for(REQUEST),
            get_settings(),
            None,
            None,
            semaphore,
            "request-id",
        )
    )
    done = next(event for event in events if isinstance(event, DoneEvent))

    assert done.result.result.model_dump(mode="json") == VALID_RESULT
    assert done.result.prompt_version == DEFAULT_PROMPT_VERSION


def test_duration_can_be_unavailable_without_failing(monkeypatch) -> None:
    monkeypatch.setattr(llm_service, "_get_router", lambda: FakeRouter(_response()))
    monkeypatch.setattr(llm_service, "_elapsed_ms", lambda started: None)

    result = llm_service.generate_estimation(REQUEST)

    assert result["result"] == VALID_RESULT
    assert result["prompt_version"] == DEFAULT_PROMPT_VERSION
    assert result["duration_ms"] is None
