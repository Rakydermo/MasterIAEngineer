"""Demo: cache exacto en modo local (memoria), sin Redis, sin Docker, sin red."""

import os
from types import SimpleNamespace

# Configuración local: cache en memoria, sin Redis.
os.environ["ANTHROPIC_API_KEY"] = "test"
os.environ["LLM_MODEL"] = "anthropic/claude-haiku-4-5"
os.environ["CACHE_ENABLED"] = "true"
os.environ["CACHE_BACKEND"] = "memory"
os.environ["LOG_LEVEL"] = "INFO"

import structlog
from fastapi.testclient import TestClient

from app.main import app
from app.services import llm_service
from app.services.cache import reset_cache_state

calls = {"count": 0}


class FakeRouter:
    def completion(self, **kwargs):
        calls["count"] += 1
        return SimpleNamespace(
            model="claude-haiku-4-5-20251001",
            choices=[SimpleNamespace(message=SimpleNamespace(content="## Estimación de prueba"))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150),
        )


structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),
    cache_logger_on_first_use=False,
)

llm_service._get_router = lambda: FakeRouter()
reset_cache_state()

payload = {
    "transcription": (
        "Reunión de equipo sobre la app de inventario para el cliente de logística "
        "en el almacén, con seguimiento de stock y alertas de reposición."
    )
}

with TestClient(app) as client:
    for n in (1, 2):
        response = client.post("/api/v1/estimate", json=payload)
        body = response.json()
        print(f"\n--- REQUEST {n} ---")
        print(f"HTTP {response.status_code}")
        print(f"cache_hit: {body.get('cache_hit')}")
        print(f"usage: {body.get('usage')}")
        print(f"estimation: {body.get('estimation')!r}")

print(f"\nLlamadas al proveedor: {calls['count']} (esperado: 1)")
