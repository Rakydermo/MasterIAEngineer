"""The old static context endpoint must be gone after prompt versioning."""

from fastapi.testclient import TestClient

from app.main import app


def test_context_endpoint_is_removed() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/context")

    assert response.status_code == 404
    assert response.headers.get("x-request-id")
