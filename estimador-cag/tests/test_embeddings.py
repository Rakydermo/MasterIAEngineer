from types import SimpleNamespace

import pytest

from app.config import Settings
from app.services import embeddings as embeddings_module
from app.services.embeddings import (
    EMBEDDING_DIMENSIONS,
    EmbeddingError,
    embed_description,
    make_custom_vectorizer,
)


def _settings(**overrides) -> Settings:
    values = {
        "LLM_MODEL": "anthropic/claude-haiku-4-5",
        "ANTHROPIC_API_KEY": "test",
        "CACHE_ENABLED": True,
        "VOYAGE_API_KEY": "test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _fake_response(dimensions: int = EMBEDDING_DIMENSIONS) -> SimpleNamespace:
    return SimpleNamespace(
        data=[SimpleNamespace(embedding=[0.01] * dimensions)],
    )


def test_embed_description_uses_litellm_and_validates_dimension(monkeypatch) -> None:
    calls: dict[str, object] = {}

    def fake_embedding(**kwargs) -> SimpleNamespace:
        calls.update(kwargs)
        return _fake_response()

    monkeypatch.setattr(embeddings_module, "get_settings", lambda: _settings())
    monkeypatch.setattr(embeddings_module.litellm, "embedding", fake_embedding)

    vector = embed_description("una descripción cualquiera")

    assert len(vector) == EMBEDDING_DIMENSIONS
    assert calls["model"] == "voyage/voyage-4-lite"
    assert calls["input"] == ["una descripción cualquiera"]
    assert calls["timeout"] == 10
    assert calls["api_key"] == "test"
    assert "input_type" not in calls


def test_embed_description_rejects_wrong_dimension(monkeypatch) -> None:
    monkeypatch.setattr(embeddings_module, "get_settings", lambda: _settings())
    monkeypatch.setattr(
        embeddings_module.litellm,
        "embedding",
        lambda **kwargs: _fake_response(3),
    )

    with pytest.raises(EmbeddingError, match=f"expected {EMBEDDING_DIMENSIONS}"):
        embed_description("texto")


def test_embed_description_forwards_input_type_when_requested(monkeypatch) -> None:
    calls: dict[str, object] = {}

    def fake_embedding(**kwargs) -> SimpleNamespace:
        calls.update(kwargs)
        return _fake_response()

    monkeypatch.setattr(embeddings_module, "get_settings", lambda: _settings())
    monkeypatch.setattr(embeddings_module.litellm, "embedding", fake_embedding)

    embed_description("texto", input_type="document")

    assert calls["input_type"] == "document"


def test_embedding_failure_does_not_leak_provider_text(monkeypatch) -> None:
    monkeypatch.setattr(embeddings_module, "get_settings", lambda: _settings())

    def failing_embedding(**kwargs):
        raise RuntimeError("secret from provider")

    monkeypatch.setattr(embeddings_module.litellm, "embedding", failing_embedding)

    with pytest.raises(EmbeddingError) as error:
        embed_description("texto")

    assert "secret" not in str(error.value)
    assert "RuntimeError" in str(error.value)


def test_custom_vectorizer_uses_the_same_transport(monkeypatch) -> None:
    monkeypatch.setattr(embeddings_module, "get_settings", lambda: _settings())
    monkeypatch.setattr(
        embeddings_module.litellm,
        "embedding",
        lambda **kwargs: _fake_response(),
    )

    vectorizer = make_custom_vectorizer()
    vector = vectorizer.embed("texto")

    assert len(vector) == EMBEDDING_DIMENSIONS
