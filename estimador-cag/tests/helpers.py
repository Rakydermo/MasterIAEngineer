import hashlib
import json
from enum import Enum

from app.schemas.estimation import (
    DetailLevel,
    EstimationRequest,
    OutputFormat,
    ProjectType,
)
from app.services.embeddings import EMBEDDING_DIMENSIONS

DESCRIPTION = "A web platform for managing warehouse inventory with alerts"

VALID_RESULT = {
    "summary": "Estimación de prueba",
    "total_duration_weeks": 10,
    "total_cost_eur": 12000,
    "confidence_pct": 80,
    "phases": [
        {
            "name": "Design",
            "duration_weeks": 4,
            "cost_eur": 4000,
            "confidence_pct": 90,
            "assumptions": [],
        },
        {
            "name": "Build",
            "duration_weeks": 6,
            "cost_eur": 8000,
            "confidence_pct": 70,
            "assumptions": [],
        },
    ],
}
VALID_RESULT_JSON = json.dumps(VALID_RESULT)


def make_request(**overrides) -> EstimationRequest:
    values = {
        "description": DESCRIPTION,
        "project_type": ProjectType.WEB_SAAS,
        "detail_level": DetailLevel.MEDIUM,
        "output_format": OutputFormat.PHASES_TABLE,
    }
    values.update(overrides)
    return EstimationRequest(**values)


def make_payload(**overrides) -> dict[str, str]:
    """Build a JSON payload without validating it, so invalid cases can be sent."""
    values = {
        "description": DESCRIPTION,
        "project_type": ProjectType.WEB_SAAS.value,
        "detail_level": DetailLevel.MEDIUM.value,
        "output_format": OutputFormat.PHASES_TABLE.value,
    }
    values.update(
        {
            key: value.value if isinstance(value, Enum) else value
            for key, value in overrides.items()
        }
    )
    return values


class FakeVectorizer:
    """Deterministic, network-free embeddings for semantic-cache tests."""

    def __init__(self, dimensions: int = 1024) -> None:
        self.dimensions = dimensions
        self.calls: list[str] = []

    def _axis(self, index: int) -> list[float]:
        vector = [0.0] * self.dimensions
        vector[index] = 1.0
        return vector

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        lowered = text.lower()
        if "web" in lowered:
            return self._axis(1)
        if "mobile" in lowered or "móvil" in lowered:
            return self._axis(0)
        return self._axis(2)

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(text) for text in texts]


def fake_embed(text: str) -> list[float]:
    """Deterministic, network-free embedding: same text, same axis.

    Whitespace is collapsed so reformulations that differ only in spacing hit;
    any other change lands on a different axis and misses.
    """
    normalized = " ".join(text.split())
    digest = int(hashlib.sha256(normalized.encode("utf-8")).hexdigest(), 16)
    index = digest % (EMBEDDING_DIMENSIONS - 1) + 1
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[index] = 1.0
    return vector


def enable_semantic_cache(monkeypatch, *, mode: str = "enforce", ttl_s: int = 60):
    """Inject a hermetic semantic cache and a real ``enforce`` settings copy."""
    from app.config import get_settings
    from app.routers import estimations
    from app.services import cache as cache_module
    from app.services import llm_service
    from app.services.cache import InMemoryCache

    cache = InMemoryCache(ttl_s=ttl_s)
    effective = get_settings().model_copy(
        update={"CACHE_ENABLED": True, "SEMANTIC_CACHE_MODE": mode}
    )
    monkeypatch.setattr(cache_module, "embed_description", fake_embed)
    monkeypatch.setattr(llm_service, "get_cache", lambda: cache)
    monkeypatch.setattr(estimations, "get_cache", lambda: cache)
    monkeypatch.setattr(llm_service, "get_settings", lambda: effective)
    monkeypatch.setattr(estimations, "get_settings", lambda: effective)
    return cache
