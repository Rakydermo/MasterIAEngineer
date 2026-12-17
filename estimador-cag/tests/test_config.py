import pytest
from pydantic import ValidationError

from app.config import Settings, split_model_id


def _build(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "ANTHROPIC_API_KEY": "test",
        "LLM_STREAM_MAX_DURATION_S": None,
        "SEMANTIC_CACHE_MODE": "log_only",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_valid_configuration_is_accepted() -> None:
    settings = _build()

    assert settings.configured_models() == ["anthropic/claude-haiku-4-5"]
    assert settings.LLM_MAX_RETRIES == 0
    assert settings.LLM_MAX_CONCURRENCY == 8


def test_split_model_id() -> None:
    assert split_model_id("openai/gpt-4o-mini") == ("openai", "gpt-4o-mini")


@pytest.mark.parametrize("model", ["claude-haiku-4-5", "gemini/pro", "anthropic/"])
def test_model_without_supported_provider_is_rejected(model: str) -> None:
    with pytest.raises(ValidationError):
        _build(LLM_MODEL=model)


def test_missing_key_for_fallback_provider_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _build(LLM_FALLBACK_MODEL="openai/gpt-4o-mini", OPENAI_API_KEY=None)


def test_fallback_with_its_key_is_accepted() -> None:
    settings = _build(LLM_FALLBACK_MODEL="openai/gpt-4o-mini", OPENAI_API_KEY="test")

    assert settings.configured_models() == [
        "anthropic/claude-haiku-4-5",
        "openai/gpt-4o-mini",
    ]


@pytest.mark.parametrize(
    "field",
    [
        "LLM_CONNECT_TIMEOUT_S",
        "LLM_READ_TIMEOUT_S",
        "LLM_WRITE_TIMEOUT_S",
        "LLM_POOL_TIMEOUT_S",
    ],
)
def test_non_positive_timeout_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        _build(**{field: 0})


def test_negative_retries_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _build(LLM_MAX_RETRIES=-1)


def test_zero_concurrency_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _build(LLM_MAX_CONCURRENCY=0)


def test_cache_defaults_are_disabled() -> None:
    settings = _build()

    assert settings.CACHE_ENABLED is False
    assert settings.REDIS_URL == "redis://localhost:6379/0"
    assert settings.CACHE_TTL_S == 86400
    assert settings.CACHE_TIMEOUT_MS == 100


@pytest.mark.parametrize("field", ["CACHE_TTL_S", "CACHE_TIMEOUT_MS"])
def test_non_positive_cache_value_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        _build(**{field: 0})


def test_stream_budget_is_derived_by_default() -> None:
    settings = _build(LLM_READ_TIMEOUT_S=10)

    assert settings.LLM_STREAM_MAX_DURATION_S == 10


def test_stream_budget_with_fallback_and_retries() -> None:
    settings = _build(
        LLM_READ_TIMEOUT_S=10,
        LLM_FALLBACK_MODEL="openai/gpt-4o-mini",
        OPENAI_API_KEY="test",
        LLM_MAX_RETRIES=1,
    )

    assert settings.LLM_STREAM_MAX_DURATION_S == 30


@pytest.mark.parametrize("value", [0, -1])
def test_non_positive_stream_budget_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        _build(LLM_STREAM_MAX_DURATION_S=value)


def test_guardrail_defaults_are_log_only_without_moderation() -> None:
    settings = _build()

    assert settings.GUARDRAILS_MODERATION_BACKEND == "none"
    assert settings.GUARDRAILS_MODE == "log_only"
    assert settings.GUARDRAILS_MODERATION_MODEL == "omni-moderation-latest"
    assert settings.GUARDRAILS_MODERATION_SCORE_THRESHOLD == 0.5
    assert settings.GUARDRAILS_CONFIDENCE_MIN_PCT == 30


def test_openai_moderation_backend_requires_key() -> None:
    with pytest.raises(ValidationError):
        _build(GUARDRAILS_MODERATION_BACKEND="openai", OPENAI_API_KEY=None)


def test_openai_moderation_backend_with_key_is_accepted() -> None:
    settings = _build(GUARDRAILS_MODERATION_BACKEND="openai", OPENAI_API_KEY="test")

    assert settings.GUARDRAILS_MODERATION_BACKEND == "openai"


@pytest.mark.parametrize("backend", ["azure", ""])
def test_invalid_moderation_backend_is_rejected(backend: str) -> None:
    with pytest.raises(ValidationError):
        _build(GUARDRAILS_MODERATION_BACKEND=backend)


@pytest.mark.parametrize("mode", ["block", ""])
def test_invalid_guardrail_mode_is_rejected(mode: str) -> None:
    with pytest.raises(ValidationError):
        _build(GUARDRAILS_MODE=mode)


@pytest.mark.parametrize("value", [-1, 101])
def test_confidence_threshold_out_of_range_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        _build(GUARDRAILS_CONFIDENCE_MIN_PCT=value)


@pytest.mark.parametrize("value", [-0.1, 1.1])
def test_moderation_score_threshold_out_of_range_is_rejected(value: float) -> None:
    with pytest.raises(ValidationError):
        _build(GUARDRAILS_MODERATION_SCORE_THRESHOLD=value)


def test_embedding_defaults_are_valid() -> None:
    settings = _build()

    assert settings.EMBEDDING_MODEL == "voyage/voyage-4-lite"
    assert settings.EMBEDDING_TIMEOUT_S == 10
    assert settings.SEMANTIC_CACHE_MODE == "log_only"
    assert settings.SEMANTIC_CACHE_DISTANCE_THRESHOLD == 0.08
    assert settings.SEMANTIC_CACHE_TOP_K == 1


def test_cache_enabled_with_voyage_key_is_accepted() -> None:
    settings = _build(CACHE_ENABLED=True, VOYAGE_API_KEY="test")

    assert settings.CACHE_ENABLED is True
    assert settings.VOYAGE_API_KEY == "test"


def test_cache_enabled_without_voyage_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _build(CACHE_ENABLED=True, VOYAGE_API_KEY=None)


@pytest.mark.parametrize(
    "model",
    ["voyage-4-lite", "openai/text-embedding-3-small", "voyage/"],
)
def test_embedding_model_without_supported_provider_is_rejected(model: str) -> None:
    with pytest.raises(ValidationError):
        _build(EMBEDDING_MODEL=model)


@pytest.mark.parametrize("value", [-0.1, 2.1])
def test_distance_threshold_out_of_range_is_rejected(value: float) -> None:
    with pytest.raises(ValidationError):
        _build(SEMANTIC_CACHE_DISTANCE_THRESHOLD=value)


@pytest.mark.parametrize("value", [0, -1])
def test_non_positive_embedding_timeout_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        _build(EMBEDDING_TIMEOUT_S=value)


@pytest.mark.parametrize("value", [0, -1])
def test_non_positive_top_k_is_rejected(value: int) -> None:
    with pytest.raises(ValidationError):
        _build(SEMANTIC_CACHE_TOP_K=value)


@pytest.mark.parametrize("mode", ["block", ""])
def test_invalid_semantic_cache_mode_is_rejected(mode: str) -> None:
    with pytest.raises(ValidationError):
        _build(SEMANTIC_CACHE_MODE=mode)
