import pytest
import structlog
from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from app.main import app
from app.schemas.stream import ERROR_DETAILS
from app.services import llm_service

TRANSCRIPTION = "x" * 60

CASES = [
    ("timeout", lambda: llm_service.LLMTimeoutError("slow"), 504, None),
    ("rate_limit", lambda: llm_service.LLMRateLimitError("429"), 503, "5"),
    ("capacity", lambda: llm_service.LLMCapacityError("full"), 503, "5"),
    ("upstream", lambda: llm_service.LLMUpstreamError("down"), 502, None),
    ("config", lambda: llm_service.LLMConfigError("401"), 500, None),
    ("base", lambda: llm_service.LLMServiceError("unknown"), 500, None),
]


@pytest.mark.parametrize("name, factory, status, retry_after", CASES)
def test_each_failure_maps_to_its_status(
    monkeypatch, name, factory, status, retry_after
) -> None:
    def _boom(transcription: str) -> dict:
        raise factory()

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _boom)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == status
    assert response.headers.get("retry-after") == retry_after
    assert response.headers.get("x-request-id")


def test_provider_message_is_not_leaked(monkeypatch) -> None:
    def _boom(transcription: str) -> dict:
        raise llm_service.LLMUpstreamError("SECRET-MARKER-123 org_abc")

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _boom)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json={"transcription": TRANSCRIPTION}
        )

    assert response.status_code == 502
    assert "SECRET-MARKER-123" not in response.text
    assert "org_abc" not in response.text
    assert response.json()["detail"] == "El proveedor del LLM no está disponible"


def test_endpoint_error_logs_the_real_attempt_identity(monkeypatch) -> None:
    def _boom(transcription: str) -> dict:
        llm_service._record_llm_attempt(
            {
                "model": "gpt-4o-mini",
                "custom_llm_provider": "openai",
                "litellm_params": {
                    "metadata": {
                        "deployment": "openai/gpt-4o-mini",
                        "attempted_retries": 0,
                        "attempted_fallbacks": 1,
                    }
                },
            }
        )
        raise llm_service.LLMUpstreamError("SECRET-MARKER-123 org_abc")

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _boom)

    with TestClient(app) as client:
        with capture_logs(
            processors=(structlog.contextvars.merge_contextvars,)
        ) as logs:
            response = client.post(
                "/api/v1/estimate", json={"transcription": TRANSCRIPTION}
            )

    failed = next(
        event for event in logs if event["event"] == "estimation_endpoint_error"
    )
    assert response.status_code == 502
    assert response.json()["detail"] == ERROR_DETAILS["upstream"]
    assert "SECRET-MARKER-123" not in str(logs)
    assert failed["request_id"] == response.headers["x-request-id"]
    assert failed["provider"] == "openai"
    assert failed["model"] == "gpt-4o-mini"
    assert failed["deployment"] == "openai/gpt-4o-mini"
    assert failed["fallback"] is True
