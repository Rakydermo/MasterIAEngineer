from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.services import llm_service
from app.services.cache import InMemoryCache

FAKE_RESULT = {
    "estimation": "## Estimación de prueba",
    "model": "test-model",
    "provider": "anthropic",
    "usage": {
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "cost_usd": 0.00011,
    },
    "cache_hit": False,
}


def _fake_estimation(transcription: str) -> dict:
    return FAKE_RESULT


def test_estimate_returns_contract(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", _fake_estimation
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json={"transcription": "x" * 60}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["estimation"] == FAKE_RESULT["estimation"]
    assert body["model"] == FAKE_RESULT["model"]
    assert body["provider"] == FAKE_RESULT["provider"]
    assert body["usage"] == FAKE_RESULT["usage"]
    assert body["cache_hit"] is False


def test_estimate_rejects_short_transcription(monkeypatch) -> None:
    called = False

    def _fail_if_called(transcription: str) -> dict:
        nonlocal called
        called = True
        return FAKE_RESULT

    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", _fail_if_called
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json={"transcription": "corta"}
        )

    assert response.status_code == 422
    assert called is False


class _FakeRouter:
    """Records provider calls so the test can assert how many happened."""

    def __init__(self, response) -> None:
        self.response = response
        self.calls: list[dict] = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def _provider_response() -> SimpleNamespace:
    return SimpleNamespace(
        model="claude-haiku-4-5",
        choices=[SimpleNamespace(message=SimpleNamespace(content="## Estimación"))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30),
    )


def test_identical_requests_use_the_cache(monkeypatch) -> None:
    fake = _FakeRouter(_provider_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.001
    )
    cache = InMemoryCache(ttl_s=60)
    monkeypatch.setattr(llm_service, "get_cache", lambda: cache)

    payload = {"transcription": "x" * 60}
    with TestClient(app) as client:
        first = client.post("/api/v1/estimate", json=payload)
        second = client.post("/api/v1/estimate", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["cache_hit"] is False
    assert second.json()["cache_hit"] is True
    assert second.json()["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "cost_usd": 0.0,
    }
    assert len(fake.calls) == 1
