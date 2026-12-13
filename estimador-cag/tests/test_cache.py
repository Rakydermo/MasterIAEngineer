import json

import pytest
import structlog
from structlog.testing import capture_logs

from app.config import Settings
from app.services import cache as cache_module
from app.services.cache import (
    InMemoryCache,
    RedisCache,
    build_cache_key,
    canonical_request,
    normalize_description,
    prompt_fingerprint,
    short_cache_key,
)
from app.services.guardrails import guardrail_policy_version


class FakeRedis:
    """Stand-in for ``redis.Redis`` that records calls without a network."""

    def __init__(self, ping_error: Exception | None = None) -> None:
        self.ping_error = ping_error
        self.data: dict[str, str] = {}
        self.calls: list[tuple[str, int, str]] = []

    def ping(self) -> bool:
        if self.ping_error is not None:
            raise self.ping_error
        return True

    def get(self, key: str) -> str | None:
        return self.data.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.calls.append((key, ttl, value))
        self.data[key] = value


def _settings(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "ANTHROPIC_API_KEY": "test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _messages(transcription: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": normalize_description(transcription)},
    ]


@pytest.fixture(autouse=True)
def reset_singleton():
    cache_module.reset_cache_state()
    yield
    cache_module.reset_cache_state()


def test_normalize_strips_and_collapses_whitespace() -> None:
    assert normalize_description("  Hola   mundo \n nuevo  ") == "Hola mundo nuevo"


def test_normalize_preserves_case_and_punctuation() -> None:
    assert normalize_description("  ¿Qué Tal?  ¡Bien! ") == "¿Qué Tal? ¡Bien!"


def test_normalize_is_idempotent() -> None:
    once = normalize_description("  a   b  ")

    assert normalize_description(once) == once


def test_in_memory_cache_hit_and_miss() -> None:
    cache = InMemoryCache(ttl_s=60)

    assert cache.get("missing") is None

    cache.set("missing", {"result": "x"})

    assert cache.get("missing") == {"result": "x"}


def test_in_memory_cache_expires_entries() -> None:
    cache = InMemoryCache(ttl_s=0)
    cache.set("key", {"result": "x"})

    assert cache.get("key") is None


def test_in_memory_cache_returns_a_copy() -> None:
    cache = InMemoryCache(ttl_s=60)
    value = {"result": "x"}
    cache.set("key", value)
    value["result"] = "mutated"

    assert cache.get("key") == {"result": "x"}


def test_redis_cache_returns_none_on_miss() -> None:
    assert RedisCache(FakeRedis(), ttl_s=60).get("missing") is None


def test_redis_cache_stores_versioned_payload_with_ttl() -> None:
    client = FakeRedis()
    cache = RedisCache(client, ttl_s=90)

    cache.set("key", {"result": "x"})

    key, ttl, raw = client.calls[0]
    assert (key, ttl) == ("key", 90)
    assert json.loads(raw) == {
        "v": cache_module.CACHE_PAYLOAD_VERSION,
        "result": "x",
    }
    assert cache.get("key") == {"result": "x"}


def test_redis_cache_rejects_other_payload_versions() -> None:
    client = FakeRedis()
    client.data["key"] = json.dumps({"v": 999, "result": "x"})

    assert RedisCache(client, ttl_s=60).get("key") is None


def test_cache_key_is_deterministic() -> None:
    first = build_cache_key(_messages("hola mundo"), 4000, 0.0, ["anthropic/model"], "v1")
    second = build_cache_key(_messages("hola mundo"), 4000, 0.0, ["anthropic/model"], "v1")

    assert first == second
    assert first.startswith("estimation:v2:")


def test_cache_key_changes_with_every_input() -> None:
    keys = {
        build_cache_key(_messages("hola"), 4000, 0.0, ["anthropic/model"], "v1"),
        build_cache_key(_messages("hola"), 2000, 0.0, ["anthropic/model"], "v1"),
        build_cache_key(_messages("hola"), 4000, 1.0, ["anthropic/model"], "v1"),
        build_cache_key(_messages("hola"), 4000, 0.0, ["anthropic/model", "openai/other"], "v1"),
        build_cache_key(_messages("adios"), 4000, 0.0, ["anthropic/model"], "v1"),
    }

    assert len(keys) == 5


def test_whitespace_only_differences_share_a_key() -> None:
    first = build_cache_key(_messages("  Reunión   de equipo "), 4000, 0.0, ["a/b"], "v1")
    second = build_cache_key(_messages("Reunión de equipo"), 4000, 0.0, ["a/b"], "v1")

    assert first == second


def test_canonical_request_and_fingerprint_ignore_only_whitespace() -> None:
    first = _messages("  Reunión   de equipo ")
    second = _messages("Reunión de equipo")

    assert canonical_request(first, 4000, 0.0, ["a/b"], "v1") == canonical_request(
        second, 4000, 0.0, ["a/b"], "v1"
    )
    assert prompt_fingerprint(first, "v1") == prompt_fingerprint(second, "v1")
    assert prompt_fingerprint(first, "v1")["message_roles"] == ["system", "user"]
    assert "Reunión de equipo" not in str(prompt_fingerprint(first, "v1"))


def test_different_transcriptions_have_different_keys() -> None:
    first = build_cache_key(_messages("proyecto A"), 4000, 0.0, ["a/b"], "v1")
    second = build_cache_key(_messages("proyecto B"), 4000, 0.0, ["a/b"], "v1")

    assert first != second


def test_prompt_version_changes_the_key_and_the_fingerprint() -> None:
    messages = _messages("proyecto de prueba")

    assert build_cache_key(messages, 4000, 0.0, ["a/b"], "v1") != build_cache_key(
        messages, 4000, 0.0, ["a/b"], "v2"
    )
    assert prompt_fingerprint(messages, "v1")["prompt_version"] == "v1"


def test_result_schema_version_changes_the_key() -> None:
    messages = _messages("proyecto de prueba")

    first = build_cache_key(messages, 4000, 0.0, ["a/b"], "v2")
    second = build_cache_key(
        messages, 4000, 0.0, ["a/b"], "v2", result_schema_version="v2"
    )
    other_format = build_cache_key(
        messages, 4000, 0.0, ["a/b"], "v2", response_format="other"
    )

    assert first != second
    assert first != other_format


@pytest.mark.parametrize(
    "overrides",
    [
        {"GUARDRAILS_MODE": "enforce"},
        {"GUARDRAILS_CONFIDENCE_MIN_PCT": 50},
        {"GUARDRAILS_MODERATION_SCORE_THRESHOLD": 0.9},
        {"GUARDRAILS_MODERATION_BACKEND": "openai", "OPENAI_API_KEY": "test"},
        {"GUARDRAILS_MODERATION_MODEL": "omni-moderation-v2"},
    ],
)
def test_guardrail_policy_version_changes_the_key(overrides) -> None:
    messages = _messages("proyecto de prueba")
    base_version = guardrail_policy_version(_settings(), "v3")
    changed_version = guardrail_policy_version(_settings(**overrides), "v3")

    base = build_cache_key(
        messages, 4000, 0.0, ["a/b"], "v3", guardrail_policy_version=base_version
    )
    changed = build_cache_key(
        messages, 4000, 0.0, ["a/b"], "v3", guardrail_policy_version=changed_version
    )

    assert base != changed


def test_short_cache_key_keeps_only_the_digest() -> None:
    key = "estimation:v2:" + "a" * 64

    assert short_cache_key(key) == "a" * 12


def test_get_cache_returns_none_when_disabled(monkeypatch) -> None:
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_ENABLED=False)
    )

    assert cache_module.get_cache() is None


def test_get_cache_is_a_singleton(monkeypatch) -> None:
    client = FakeRedis()
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_ENABLED=True)
    )
    monkeypatch.setattr(cache_module, "_build_redis_client", lambda settings: client)

    first = cache_module.get_cache()
    second = cache_module.get_cache()

    assert isinstance(first, RedisCache)
    assert first is second


def test_reset_cache_state_discards_the_instance(monkeypatch) -> None:
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_ENABLED=True)
    )
    monkeypatch.setattr(
        cache_module, "_build_redis_client", lambda settings: FakeRedis()
    )

    first = cache_module.get_cache()
    cache_module.reset_cache_state()
    second = cache_module.get_cache()

    assert first is not second


def test_get_cache_warns_when_redis_is_unreachable(monkeypatch) -> None:
    client = FakeRedis(ping_error=ConnectionError("down"))
    monkeypatch.setattr(
        cache_module, "get_settings", lambda: _settings(CACHE_ENABLED=True)
    )
    monkeypatch.setattr(cache_module, "_build_redis_client", lambda settings: client)

    with capture_logs(
        processors=(structlog.contextvars.merge_contextvars,)
    ) as logs:
        cache = cache_module.get_cache()

    assert isinstance(cache, RedisCache)
    assert any(
        event["event"] == "cache_unavailable" and event["operation"] == "ping"
        for event in logs
    )
