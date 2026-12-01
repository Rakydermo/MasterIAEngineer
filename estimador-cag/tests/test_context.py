"""The read-only CAG context endpoint must not touch the LLM, cache or capacity."""

import pytest
from fastapi.testclient import TestClient

from app.context.examples import ESTIMATION_EXAMPLES
from app.main import app
from app.services.llm_service import build_system_prompt


def test_context_returns_prompt_and_examples_without_side_effects(monkeypatch) -> None:
    def _fail(*args, **kwargs):
        pytest.fail("El endpoint de contexto no debe llamar a la capa LLM ni a la caché")

    for name in (
        "generate_estimation",
        "get_cache",
        "_get_semaphore",
        "open_estimation_stream",
    ):
        monkeypatch.setattr(f"app.routers.estimations.{name}", _fail)

    with TestClient(app) as client:
        response = client.get("/api/v1/context")

    assert response.status_code == 200
    assert response.headers.get("x-request-id")
    body = response.json()
    assert body["system_prompt"] == build_system_prompt()
    assert len(body["examples"]) == len(ESTIMATION_EXAMPLES)
    assert all(
        set(example) == {"meeting_summary", "estimation"}
        for example in body["examples"]
    )
    assert "ANTHROPIC_API_KEY" not in response.text
    assert "OPENAI_API_KEY" not in response.text
