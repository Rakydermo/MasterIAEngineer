import structlog
from fastapi.testclient import TestClient
from litellm import Router
from structlog.testing import capture_logs

from app.config import Settings
from app.main import app
from app.services import llm_service
from tests.helpers import make_payload

FAKE_RESULT = {
    "estimation": "## Estimación de prueba",
    "model": "test-model",
    "provider": "anthropic",
    "usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30},
    "prompt_version": "v1",
}


def test_every_response_carries_a_request_id() -> None:
    with TestClient(app) as client:
        healthy = client.get("/health")
        not_found = client.get("/does-not-exist")
        invalid = client.post("/api/v1/estimate", json=make_payload(description="short"))

    assert healthy.status_code == 200
    assert healthy.headers["x-request-id"]
    assert not_found.status_code == 404
    assert not_found.headers["x-request-id"]
    assert invalid.status_code == 422
    assert invalid.headers["x-request-id"]


def test_two_requests_get_different_ids() -> None:
    with TestClient(app) as client:
        first = client.get("/health")
        second = client.get("/health")

    assert first.headers["x-request-id"] != second.headers["x-request-id"]


def test_client_supplied_id_is_ignored() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/health", headers={"X-Request-ID": "client-controlled-value"}
        )

    assert response.headers["x-request-id"] != "client-controlled-value"
    assert len(response.headers["x-request-id"]) == 32


def test_log_request_id_matches_the_response(monkeypatch) -> None:
    def _fake(request) -> dict:
        structlog.get_logger().info("fake_estimation_completed")
        return FAKE_RESULT

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fake)

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post(
                "/api/v1/estimate", json=make_payload()
            )

    request_id = response.headers["x-request-id"]
    assert any(event.get("request_id") == request_id for event in logs)


def test_request_completed_logs_status_duration_and_request_id() -> None:
    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            ok = client.get("/health")
            invalid = client.post("/api/v1/estimate", json=make_payload(description="short"))
            missing = client.get("/does-not-exist")

    events = [event for event in logs if event["event"] == "request_completed"]
    assert [event["status_code"] for event in events] == [200, 422, 404]
    assert [event["request_id"] for event in events] == [
        ok.headers["x-request-id"],
        invalid.headers["x-request-id"],
        missing.headers["x-request-id"],
    ]
    assert all(
        event["method"] and event["path"] and isinstance(event["duration_ms"], float)
        for event in events
    )


def test_endpoint_error_log_identifies_the_real_failed_deployment(monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        LLM_MODEL="anthropic/claude-haiku-4-5",
        LLM_FALLBACK_MODEL="openai/gpt-4o-mini",
        ANTHROPIC_API_KEY="test",
        OPENAI_API_KEY="test",
    )
    monkeypatch.setattr(llm_service, "get_settings", lambda: settings)
    deployments = llm_service._build_model_list(settings)
    deployments[0]["litellm_params"]["mock_response"] = Exception("primary down")
    deployments[1]["litellm_params"]["mock_response"] = Exception("secondary SECRET")
    router = Router(model_list=deployments, num_retries=0, cache_responses=False)
    monkeypatch.setattr(llm_service, "_get_router", lambda: router)

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post(
                "/api/v1/estimate", json=make_payload()
            )

    assert response.status_code == 502
    assert "SECRET" not in response.text
    error = next(event for event in logs if event["event"] == "estimation_endpoint_error")
    assert error["provider"] == "openai"
    assert error["model"] == "gpt-4o-mini"
    assert error["request_id"] == response.headers["x-request-id"]
