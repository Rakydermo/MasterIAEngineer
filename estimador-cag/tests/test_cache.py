import json
import subprocess
import sys
from pathlib import Path

import pytest
import structlog
from structlog.testing import capture_logs

from app.config import Settings
from app.services import cache as cache_module
from app.services.cache import (
    InMemoryCache,
    RedisCache,
    SemanticHit,
    build_bucket_key,
    build_cache_key,
    normalize_description,
    prompt_fingerprint,
    short_cache_key,
)
from app.services.embeddings import EMBEDDING_DIMENSIONS
from tests.helpers import FakeVectorizer, make_request


def _settings(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "ANTHROPIC_API_KEY": "test",
        "CACHE_ENABLED": True,
        "CACHE_BACKEND": "memory",
        "VOYAGE_API_KEY": "test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _axis(index: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[index] = 1.0
    return vector


def _payload() -> dict[str, object]:
    return {
        "result": {
            "summary": "Estimación de prueba",
            "total_duration_weeks": 10,
            "total_cost_eur": 12000,
            "confidence_pct": 80,
            "phases": [],
        },
        "result_schema_version": "v1",
        "model": "anthropic/claude-haiku-4-5",
        "provider": "anthropic",
        "usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30, "cost_usd": 0.1},
        "prompt_version": "v3",
    }


@pytest.fixture(autouse=True)
def reset_singleton():
    cache_module.reset_cache_state()
    yield
    cache_module.reset_cache_state()


def test_cache_port_exposes_semantic_methods() -> None:
    cache = InMemoryCache(ttl_s=60)

    assert hasattr(cache, "lookup")
    assert hasattr(cache, "store")
    assert issubclass(SemanticHit, object)


def test_semantic_hit_with_reformulation(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    cache = InMemoryCache(ttl_s=60)
    cache.store("Mobile app with login, chat and push", "bucket-a", _payload(), _axis(0))

    hit = cache.lookup(
        "App móvil con login, chat y notificaciones push", "bucket-a", _axis(0)
    )

    assert hit is not None
    assert hit.score == pytest.approx(1.0)
    assert hit.payload == _payload()
    assert len(hit.neighbor_id) == 12
    assert "Mobile app" not in json.dumps(hit.payload)


def test_hit_between_languages_uses_same_vector(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    vectorizer = FakeVectorizer()
    first = "Mobile app with login and chat"
    second = "Aplicación móvil con login y chat"
    assert vectorizer.embed(first) == vectorizer.embed(second)

    cache = InMemoryCache(ttl_s=60)
    cache.store(first, "bucket-a", _payload(), vectorizer.embed(first))
    hit = cache.lookup(second, "bucket-a", vectorizer.embed(second))

    assert hit is not None
    assert hit.score == pytest.approx(1.0)


def test_miss_below_threshold(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    cache = InMemoryCache(ttl_s=60)
    cache.store("proyecto A", "bucket-a", _payload(), _axis(0))

    assert cache.lookup("proyecto muy distinto", "bucket-a", _axis(1)) is None


def test_miss_for_different_bucket(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    cache = InMemoryCache(ttl_s=60)
    cache.store("misma descripción", "bucket-a", _payload(), _axis(0))

    assert cache.lookup("misma descripción", "bucket-b", _axis(0)) is None


def test_expired_entry_is_not_served(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    cache = InMemoryCache(ttl_s=0)
    cache.store("proyecto", "bucket-a", _payload(), _axis(0))

    assert cache.lookup("proyecto", "bucket-a", _axis(0)) is None


def test_bucket_ignores_description_whitespace() -> None:
    first = build_bucket_key(
        make_request(description="  Reunión   de equipo para revisión "),
        4000,
        0.0,
        ["anthropic/model"],
        "v3",
        _settings(),
        guardrail_policy_version="policy",
    )
    second = build_bucket_key(
        make_request(description="Reunión de equipo para revisión"),
        4000,
        0.0,
        ["anthropic/model"],
        "v3",
        _settings(),
        guardrail_policy_version="policy",
    )

    assert first == second


def test_bucket_changes_with_every_dimension() -> None:
    request = make_request()
    settings = _settings()
    base = build_bucket_key(
        request, 4000, 0.0, ["anthropic/model"], "v3", settings, guardrail_policy_version="p"
    )
    variants = [
        build_bucket_key(
            request, 2000, 0.0, ["anthropic/model"], "v3", settings, guardrail_policy_version="p"
        ),
        build_bucket_key(
            request, 4000, 1.0, ["anthropic/model"], "v3", settings, guardrail_policy_version="p"
        ),
        build_bucket_key(
            request,
            4000,
            0.0,
            ["anthropic/model", "openai/other"],
            "v3",
            settings,
            guardrail_policy_version="p",
        ),
        build_bucket_key(
            request, 4000, 0.0, ["anthropic/model"], "v2", settings, guardrail_policy_version="p"
        ),
        build_bucket_key(
            request,
            4000,
            0.0,
            ["anthropic/model"],
            "v3",
            settings,
            result_schema_version="v2",
            guardrail_policy_version="p",
        ),
        build_bucket_key(
            request, 4000, 0.0, ["anthropic/model"], "v3", settings, guardrail_policy_version="q"
        ),
        build_bucket_key(
            make_request(output_format="narrative"),
            4000,
            0.0,
            ["anthropic/model"],
            "v3",
            settings,
            guardrail_policy_version="p",
        ),
        build_bucket_key(
            request,
            4000,
            0.0,
            ["anthropic/model"],
            "v3",
            _settings(EMBEDDING_MODEL="voyage/voyage-4"),
            guardrail_policy_version="p",
        ),
    ]

    assert len({base, *variants}) == len(variants) + 1


class FakeSemanticCache:
    """Test double for ``redisvl.SemanticCache``."""

    def __init__(self) -> None:
        self.check_kwargs: dict[str, object] = {}
        self.store_kwargs: dict[str, object] = {}

    def check(self, **kwargs) -> list[dict[str, object]]:
        self.check_kwargs = kwargs
        payload = {"v": cache_module.CACHE_PAYLOAD_VERSION, **_payload()}
        return [
            {
                "response": json.dumps(payload),
                "vector_distance": 0.02,
                "key": "estimator_semantic_cache:abc",
            }
        ]

    def store(self, **kwargs) -> str:
        self.store_kwargs = kwargs
        return "estimator_semantic_cache:abc"


def test_redis_backend_uses_bucket_filter_and_returns_similarity(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())
    fake = FakeSemanticCache()
    cache = RedisCache(fake, ttl_s=90)

    hit = cache.lookup("descripción", "bucket-a", _axis(0))

    assert hit is not None
    assert hit.score == pytest.approx(0.98)
    assert hit.payload == _payload()
    assert "bucket" in str(fake.check_kwargs["filter_expression"])
    assert fake.check_kwargs["vector"] == _axis(0)

    cache.store("descripción", "bucket-a", _payload(), _axis(0))
    assert fake.store_kwargs["prompt"] == "descripción"
    assert fake.store_kwargs["filters"] == {"bucket": "bucket-a"}
    assert fake.store_kwargs["vector"] == _axis(0)


def test_semantic_cache_is_configured_without_ttl_refresh(monkeypatch) -> None:
    import redisvl.extensions.cache.llm as llm_cache_module

    from app.services import embeddings as embeddings_module

    captured: dict[str, object] = {}

    class FakeSemanticCacheClass:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(embeddings_module, "embed_description", lambda text: _axis(0))
    monkeypatch.setattr(llm_cache_module, "SemanticCache", FakeSemanticCacheClass)

    cache_module._build_semantic_cache(_settings(), object())

    assert captured["name"] == cache_module.SEMANTIC_INDEX_NAME
    assert captured["filterable_fields"] == [{"name": "bucket", "type": "tag"}]
    assert captured["distance_threshold"] == 0.08
    assert captured["ttl"] == 86400
    assert captured["refresh_ttl_on_hit"] is False


class FakeRedis:
    def __init__(self, ping_error: Exception | None = None) -> None:
        self.ping_error = ping_error
        self.data: dict[str, str] = {}

    def ping(self) -> bool:
        if self.ping_error is not None:
            raise self.ping_error
        return True

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.data[key] = value


def test_get_cache_returns_none_when_disabled(monkeypatch) -> None:
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_ENABLED=False)
    )

    assert cache_module.get_cache() is None


def test_get_cache_works_on_fresh_process() -> None:
    """No ``reset_cache_state()`` first: module globals must be import-safe."""
    code = (
        "from app.config import Settings;"
        "from app.services import cache as c;"
        "c.get_settings = lambda: Settings(_env_file=None, "
        "LLM_MODEL='anthropic/claude-haiku-4-5', ANTHROPIC_API_KEY='test', "
        "CACHE_ENABLED=True, CACHE_BACKEND='memory');"
        "assert c.get_cache() is not None"
    )
    project_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=project_root,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr


def test_get_cache_is_a_singleton_in_memory(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())

    first = cache_module.get_cache()
    second = cache_module.get_cache()

    assert isinstance(first, InMemoryCache)
    assert first is second


def test_get_cache_is_a_singleton_with_redis(monkeypatch) -> None:
    client = FakeRedis()
    fake = FakeSemanticCache()
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_BACKEND="redis")
    )
    monkeypatch.setattr(cache_module, "_build_redis_client", lambda settings: client)
    monkeypatch.setattr(cache_module, "_build_semantic_cache", lambda settings, client: fake)

    first = cache_module.get_cache()
    second = cache_module.get_cache()

    assert isinstance(first, RedisCache)
    assert first is second


def test_reset_cache_state_discards_the_instance(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "get_settings", lambda: _settings())

    first = cache_module.get_cache()
    cache_module.reset_cache_state()
    second = cache_module.get_cache()

    assert first is not second


def test_get_cache_warns_when_redis_is_unreachable(monkeypatch) -> None:
    client = FakeRedis(ping_error=ConnectionError("down"))
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_BACKEND="redis")
    )
    monkeypatch.setattr(cache_module, "_build_redis_client", lambda settings: client)
    monkeypatch.setattr(
        cache_module,
        "_build_semantic_cache",
        lambda settings, client: FakeSemanticCache(),
    )

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        cache = cache_module.get_cache()

    assert isinstance(cache, RedisCache)
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "ping"
        for event in logs
    )


def test_get_cache_fails_open_when_vectorizer_cannot_be_built(monkeypatch) -> None:
    attempts: list[int] = []

    def fail(settings, client):
        attempts.append(1)
        raise ValueError("Failed to validate embed method: AuthenticationError")

    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_BACKEND="redis")
    )
    monkeypatch.setattr(cache_module, "_build_redis_client", lambda settings: FakeRedis())
    monkeypatch.setattr(cache_module, "_build_semantic_cache", fail)

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        assert cache_module.get_cache() is None
        assert cache_module.get_cache() is None

    assert len(attempts) == 1
    assert any(
        event["event"] == "cache_unavailable"
        and event["operation"] == "init"
        and event["error_type"] == "ValueError"
        for event in logs
    )


def test_legacy_helpers_remain_stable() -> None:
    assert normalize_description("  Hola   mundo ") == "Hola mundo"
    assert build_cache_key([], 4000, 0.0, ["a/b"], "v1").startswith("estimation:v2:")
    assert prompt_fingerprint([], "v1")["prompt_version"] == "v1"
    assert short_cache_key("estimation:v2:" + "a" * 64) == "a" * 12


class FailingCache:
    def lookup(self, description, bucket, vector=None):
        raise TimeoutError("store timed out")

    def store(self, description, bucket, payload, vector=None):
        raise ConnectionError("store down")


def _raise(failure: Exception):
    def _fail(text: str) -> list[float]:
        raise failure

    return _fail


@pytest.mark.parametrize(
    "failure, operation",
    [
        (ConnectionError("embed down"), "embed"),
        (TimeoutError("embed timed out"), "embed"),
    ],
)
def test_semantic_lookup_fails_open_on_embedding_failure(
    monkeypatch, failure, operation
) -> None:
    monkeypatch.setattr(cache_module, "embed_description", _raise(failure))

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        outcome = cache_module.semantic_lookup(
            FailingCache(), "descripción", "bucket-a"
        )

    assert outcome.hit is None
    assert outcome.vector is None
    assert outcome.embedding_ms is not None
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == operation
        for event in logs
    )


def test_semantic_lookup_fails_open_on_store_failure(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "embed_description", lambda text: _axis(0))

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        outcome = cache_module.semantic_lookup(FailingCache(), "descripción", "bucket-a")

    assert outcome.hit is None
    assert outcome.vector == _axis(0)
    assert outcome.lookup_ms is not None
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "lookup"
        for event in logs
    )


def test_semantic_store_fails_open_on_store_failure(monkeypatch) -> None:
    monkeypatch.setattr(cache_module, "embed_description", lambda text: _axis(0))

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        cache_module.semantic_store(
            FailingCache(), "descripción", "bucket-a", _payload(), _axis(0)
        )

    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "store"
        for event in logs
    )


def test_fail_open_warnings_never_include_the_description(monkeypatch) -> None:
    marker = "SECRETO-DESCRIPCION"
    monkeypatch.setattr(
        cache_module, "embed_description", _raise(ConnectionError("embed down"))
    )

    with capture_logs(processors=(structlog.contextvars.merge_contextvars,)) as logs:
        cache_module.semantic_lookup(FailingCache(), marker, "bucket-a")

    assert marker not in str(logs)
