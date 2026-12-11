from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import make_payload

INTERNAL_RESULT = {
    "estimation": "## Estimación de prueba",
    "prompt_version": "v1",
}


def _fake_estimation(request) -> dict:
    return INTERNAL_RESULT


def _post(monkeypatch, payload: dict):
    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fake_estimation)
    with TestClient(app) as client:
        return client.post("/api/v1/estimate", json=payload)


def test_blank_description_is_rejected_without_calling_the_provider(monkeypatch) -> None:
    called = False

    def _fail_if_called(request) -> dict:
        nonlocal called
        called = True
        return INTERNAL_RESULT

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fail_if_called)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json=make_payload(description=" " * 50)
        )

    assert response.status_code == 422
    assert called is False


def test_too_long_description_is_rejected_without_calling_the_provider(monkeypatch) -> None:
    called = False

    def _fail_if_called(request) -> dict:
        nonlocal called
        called = True
        return INTERNAL_RESULT

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fail_if_called)

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/estimate", json=make_payload(description="x" * 2001)
        )

    assert response.status_code == 422
    assert called is False


def test_missing_field_is_rejected(monkeypatch) -> None:
    called = False

    def _fail_if_called(request) -> dict:
        nonlocal called
        called = True
        return INTERNAL_RESULT

    monkeypatch.setattr("app.routers.estimations.generate_estimation", _fail_if_called)
    payload = make_payload()
    del payload["output_format"]

    with TestClient(app) as client:
        response = client.post("/api/v1/estimate", json=payload)

    assert response.status_code == 422
    assert called is False


def test_maximum_length_is_accepted(monkeypatch) -> None:
    response = _post(monkeypatch, make_payload(description="x" * 2000))

    assert response.status_code == 200
