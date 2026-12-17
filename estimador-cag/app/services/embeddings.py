"""Embedding transport for the semantic cache.

All provider traffic goes through ``litellm.embedding``; this module never builds
a provider client. The vector dimension is fixed so the Redis index stays stable.
"""

from __future__ import annotations

from typing import Literal

import litellm

from app.config import Settings, get_settings, split_model_id

EMBEDDING_DIMENSIONS = 1024


class EmbeddingError(Exception):
    """The embedding could not be produced or has an unexpected shape."""


def embedding_bucket_id(settings: Settings) -> str:
    """Identify the vector space; a change here invalidates old entries."""
    return f"{settings.EMBEDDING_MODEL}:{EMBEDDING_DIMENSIONS}"


def _api_key_for(settings: Settings, provider: str) -> str | None:
    """Resolve the key of the configured embedding provider."""
    if provider == "voyage":
        return settings.VOYAGE_API_KEY
    return None


def embed_description(
    text: str, *, input_type: Literal["document", "query"] | None = None
) -> list[float]:
    """Embed one description through LiteLLM and validate its dimension."""
    settings = get_settings()
    provider, _ = split_model_id(settings.EMBEDDING_MODEL)
    kwargs: dict[str, object] = {}
    if input_type is not None:
        kwargs["input_type"] = input_type
    try:
        response = litellm.embedding(
            model=settings.EMBEDDING_MODEL,
            input=[text],
            timeout=settings.EMBEDDING_TIMEOUT_S,
            api_key=_api_key_for(settings, provider),
            **kwargs,
        )
    except Exception as exc:
        raise EmbeddingError(f"embedding call failed: {type(exc).__name__}") from exc

    try:
        data = getattr(response, "data", None)
        if data is None:
            data = response["data"]
        item = data[0]
        raw = item["embedding"] if hasattr(item, "__getitem__") else item.embedding
        vector = [float(value) for value in raw]
    except Exception as exc:
        raise EmbeddingError(f"invalid embedding response: {type(exc).__name__}") from exc

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise EmbeddingError(
            f"expected {EMBEDDING_DIMENSIONS} dimensions, got {len(vector)}"
        )
    return vector


def make_custom_vectorizer():
    """Build the RedisVL adapter around the shared embedding transport."""
    from redisvl.utils.vectorize import CustomVectorizer

    return CustomVectorizer(
        embed=embed_description,
        embed_many=lambda texts: [embed_description(text) for text in texts],
    )
