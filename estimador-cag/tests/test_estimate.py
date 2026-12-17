from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.prompts.loader import DEFAULT_PROMPT_VERSION
from app.schemas.stream import ERROR_DETAILS
from app.services import llm_service
from tests.helpers import VALID_RESULT, VALID_RESULT_JSON, enable_semantic_cache, make_payload

INTERNAL_RESULT = {
    "result": VALID_RESULT,
    "model": "test-model",
    "provider": "anthropic",
    "usage": {
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "cost_usd": 0.00011,
    },
    "cache_hit": False,
    "prompt_version": "v2",
    "duration_ms": 1.0,
}


def _fake_estimation(request) -> dict:
    return INTERNAL_RESULT


def test_estimate_returns_only_result_and_prompt_version(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", _fake_estimation
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json=make_payload())

    assert response.status_code == 200
    assert response.json() == {
        "result": VALID_RESULT,
        "prompt_version": "v2",
    }
    assert response.headers.get("x-request-id")


def test_estimate_maps_invalid_output_to_actionable_502(monkeypatch) -> None:
    def _fail(request) -> dict:
        raise llm_service.LLMInvalidOutputError("detalle rechazado SECRETO")

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fail)

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json=make_payload())

    detail = response.json()["detail"]
    assert response.status_code == 502
    assert detail == ERROR_DETAILS["invalid_output"]
    assert "vuelve a intentarlo" in detail
    assert "request_id" in detail
    assert "SECRETO" not in detail
    assert response.headers.get("x-request-id")


def test_estimate_rejects_short_description(monkeypatch) -> None:
    called = False

    def _fail_if_called(request) -> dict:
        nonlocal called
        called = True
        return INTERNAL_RESULT

    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", _fail_if_called
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json=make_payload(description="corta")
        )

    assert response.status_code == 422
    assert called is False


def test_estimate_rejects_unknown_enum(monkeypatch) -> None:
    called = False

    def _fail_if_called(request) -> dict:
        nonlocal called
        called = True
        return INTERNAL_RESULT

    monkeypatch.setattr(
        "app.routers.estimations.generate_estimation", _fail_if_called
    )
    payload = make_payload()
    payload["project_type"] = "unknown"

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json=payload)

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
        choices=[SimpleNamespace(message=SimpleNamespace(content=VALID_RESULT_JSON))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30),
    )


def test_identical_requests_use_the_cache(monkeypatch) -> None:
    fake = _FakeRouter(_provider_response())
    monkeypatch.setattr(llm_service, "_get_router", lambda: fake)
    monkeypatch.setattr(
        llm_service.litellm, "completion_cost", lambda completion_response: 0.001
    )
    enable_semantic_cache(monkeypatch)

    payload = make_payload()
    with TestClient(app) as client:
        first = client.post("/api/v1/estimate", json=payload)
        second = client.post("/api/v1/estimate", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == {"result": VALID_RESULT, "prompt_version": DEFAULT_PROMPT_VERSION}
    assert second.json() == first.json()
    assert len(fake.calls) == 1
