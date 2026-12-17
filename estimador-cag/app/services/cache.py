"""Semantic cache for generated estimations.

The cache is optional and every failure is degraded to a miss by the caller.
Entries are grouped by a deterministic bucket; similarity is computed on the
embedding of the free-text description.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

import redis
import structlog

from app.config import Settings, get_settings
from app.schemas.estimation import RESULT_SCHEMA_VERSION, EstimationRequest
from app.services.embeddings import embed_description, embedding_bucket_id

log = structlog.get_logger()

CACHE_KEY_PREFIX = "estimation:v2"
# Bumped when the structured-result contract replaced the text response.
CACHE_PAYLOAD_VERSION = 5
SEMANTIC_INDEX_NAME = "estimator_semantic_cache"

_WHITESPACE = re.compile(r"\s+")

_cache_lock = threading.Lock()
_cache: Cache | None = None
_cache_init_failed = False


class Cache(Protocol):
    """Storage contract used by the estimation service."""

    def lookup(
        self, description: str, bucket: str, vector: list[float] | None = None
    ) -> SemanticHit | None:
        """Return the closest entry in ``bucket``, or ``None`` on a miss."""

    def store(
        self,
        description: str,
        bucket: str,
        payload: dict[str, Any],
        vector: list[float] | None = None,
    ) -> None:
        """Store ``payload`` under ``bucket`` until it expires."""


@dataclass(frozen=True)
class SemanticHit:
    """A cache hit with traceable similarity, never with raw description."""

    payload: dict[str, Any]
    score: float
    neighbor_id: str


@dataclass(frozen=True)
class SemanticLookup:
    """Outcome of a fault-tolerant lookup, including the vector already paid for."""

    hit: SemanticHit | None
    vector: list[float] | None
    embedding_ms: float | None
    lookup_ms: float | None


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def _warn_unavailable(operation: str, exc: Exception) -> None:
    """Emit a bounded warning: provider exceptions may echo sensitive content."""
    log.warning(
        "cache_unavailable",
        operation=operation,
        error_type=type(exc).__name__,
        complete=False,
    )


def semantic_lookup(
    cache: Cache,
    description: str,
    bucket: str,
    vector: list[float] | None = None,
) -> SemanticLookup:
    """Embed and look up, degrading any failure to a miss without leaking text."""
    normalized = normalize_description(description)
    embedding_ms: float | None = None
    if vector is None:
        started = time.perf_counter()
        try:
            vector = embed_description(normalized)
        except Exception as exc:
            embedding_ms = _elapsed_ms(started)
            _warn_unavailable("embed", exc)
            return SemanticLookup(None, None, embedding_ms, None)
        embedding_ms = _elapsed_ms(started)

    started = time.perf_counter()
    try:
        hit = cache.lookup(normalized, bucket, vector)
    except Exception as exc:
        _warn_unavailable("lookup", exc)
        hit = None
    return SemanticLookup(hit, vector, embedding_ms, _elapsed_ms(started))


def semantic_store(
    cache: Cache,
    description: str,
    bucket: str,
    payload: dict[str, Any],
    vector: list[float] | None = None,
) -> None:
    """Store a validated entry, degrading any failure to a silent miss."""
    normalized = normalize_description(description)
    if vector is None:
        try:
            vector = embed_description(normalized)
        except Exception as exc:
            _warn_unavailable("embed", exc)
            return
    try:
        cache.store(normalized, bucket, payload, vector)
    except Exception as exc:
        _warn_unavailable("store", exc)


def normalize_description(text: str) -> str:
    """Collapse whitespace so equivalent descriptions share a rendering."""
    return _WHITESPACE.sub(" ", text).strip()


def _default_guardrail_policy_version(prompt_version: str) -> str:
    """Derive the policy version from current settings when no caller supplies it."""
    from app.services.guardrails import guardrail_policy_version

    return guardrail_policy_version(get_settings(), prompt_version)


def canonical_request(
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
    deployments: list[str],
    prompt_version: str,
    result_schema_version: str = RESULT_SCHEMA_VERSION,
    response_format: str = "estimation_result",
    guardrail_policy_version: str | None = None,
) -> dict[str, Any]:
    """Return the canonical payload shared by the legacy key and the log."""
    return {
        "v": CACHE_PAYLOAD_VERSION,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "deployments": deployments,
        "prompt_version": prompt_version,
        "result_schema_version": result_schema_version,
        "response_format": response_format,
        "guardrail_policy_version": guardrail_policy_version
        or _default_guardrail_policy_version(prompt_version),
    }


def build_cache_key(
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
    deployments: list[str],
    prompt_version: str,
    result_schema_version: str = RESULT_SCHEMA_VERSION,
    response_format: str = "estimation_result",
    guardrail_policy_version: str | None = None,
) -> str:
    """Legacy exact-match key. Kept for old logs/tests; the service does not use it."""
    raw = json.dumps(
        canonical_request(
            messages,
            max_tokens,
            temperature,
            deployments,
            prompt_version,
            result_schema_version,
            response_format,
            guardrail_policy_version,
        ),
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{CACHE_KEY_PREFIX}:{digest}"


def build_bucket_key(
    request: EstimationRequest,
    max_tokens: int,
    temperature: float,
    deployments: list[str],
    prompt_version: str,
    settings: Settings,
    result_schema_version: str = RESULT_SCHEMA_VERSION,
    response_format: str = "estimation_result",
    guardrail_policy_version: str | None = None,
) -> str:
    """Derive the deterministic bucket that contains the vector search."""
    raw = json.dumps(
        {
            "v": CACHE_PAYLOAD_VERSION,
            "project_type": request.project_type.value,
            "detail_level": request.detail_level.value,
            "output_format": request.output_format.value,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "deployments": deployments,
            "prompt_version": prompt_version,
            "result_schema_version": result_schema_version,
            "response_format": response_format,
            "guardrail_policy_version": guardrail_policy_version
            or _default_guardrail_policy_version(prompt_version),
            "embedding": embedding_bucket_id(settings),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def prompt_fingerprint(
    messages: list[dict[str, str]],
    prompt_version: str,
    result_schema_version: str = RESULT_SCHEMA_VERSION,
) -> dict[str, Any]:
    """Describe a prompt without persisting its literal content in logs."""
    raw = json.dumps(messages, sort_keys=True, ensure_ascii=False)
    return {
        "prompt_version": prompt_version,
        "result_schema_version": result_schema_version,
        "message_roles": [message["role"] for message in messages],
        "message_lengths": [len(message["content"]) for message in messages],
        "prompt_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    }


def short_cache_key(key: str) -> str:
    """Return the digest fragment used in logs."""
    return key.rsplit(":", 1)[-1][:12]


def _encode(value: dict[str, Any]) -> dict[str, Any]:
    """Version the stored payload so a schema change cannot serve old shapes."""
    return {"v": CACHE_PAYLOAD_VERSION, **value}


def _decode(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Drop the version marker and reject payloads from another schema."""
    if payload.get("v") != CACHE_PAYLOAD_VERSION:
        return None
    return {name: item for name, item in payload.items() if name != "v"}


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


def _neighbor_id(description: str, bucket: str) -> str:
    raw = f"{bucket}:{description}".encode()
    return hashlib.sha256(raw).hexdigest()[:12]


@dataclass
class _MemoryEntry:
    vector: list[float]
    payload: dict[str, Any]
    expires_at: float
    neighbor_id: str


class InMemoryCache:
    """Process-local semantic cache with cosine search, used by tests."""

    def __init__(self, ttl_s: int) -> None:
        self._ttl_s = ttl_s
        self._entries: dict[str, list[_MemoryEntry]] = {}
        self._lock = threading.Lock()

    def lookup(
        self, description: str, bucket: str, vector: list[float] | None = None
    ) -> SemanticHit | None:
        settings = get_settings()
        query = vector if vector is not None else embed_description(description)
        minimum = 1.0 - settings.SEMANTIC_CACHE_DISTANCE_THRESHOLD
        with self._lock:
            candidates = [
                entry
                for entry in self._entries.get(bucket, [])
                if entry.expires_at > time.monotonic()
            ]
            if not candidates:
                return None
            best = max(candidates, key=lambda entry: _cosine(query, entry.vector))
            score = _cosine(query, best.vector)
            if score < minimum:
                return None
            return SemanticHit(
                payload=copy.deepcopy(best.payload),
                score=score,
                neighbor_id=best.neighbor_id,
            )

    def store(
        self,
        description: str,
        bucket: str,
        payload: dict[str, Any],
        vector: list[float] | None = None,
    ) -> None:
        stored = vector if vector is not None else embed_description(description)
        entry = _MemoryEntry(
            vector=list(stored),
            payload=copy.deepcopy(payload),
            expires_at=time.monotonic() + self._ttl_s,
            neighbor_id=_neighbor_id(description, bucket),
        )
        with self._lock:
            entries = [
                item
                for item in self._entries.get(bucket, [])
                if item.neighbor_id != entry.neighbor_id
                and item.expires_at > time.monotonic()
            ]
            entries.append(entry)
            self._entries[bucket] = entries

    def get(self, key: str) -> dict[str, Any] | None:
        """Legacy exact read, retained for older tests."""
        with self._lock:
            entries = self._entries.get(key)
            if not entries:
                return None
            return copy.deepcopy(entries[0].payload)

    def set(self, key: str, value: dict[str, Any]) -> None:
        """Legacy exact write, retained for older tests."""
        with self._lock:
            self._entries[key] = [
                _MemoryEntry(
                    vector=[],
                    payload=copy.deepcopy(value),
                    expires_at=time.monotonic() + self._ttl_s,
                    neighbor_id=key,
                )
            ]


class RedisCache:
    """RedisVL-backed semantic cache sharing entries across workers."""

    def __init__(self, cache: Any, ttl_s: int) -> None:
        self._cache = cache
        self._ttl_s = ttl_s

    def lookup(
        self, description: str, bucket: str, vector: list[float] | None = None
    ) -> SemanticHit | None:
        from redisvl.query.filter import Tag

        settings = get_settings()
        hits = self._cache.check(
            prompt=description,
            vector=vector,
            num_results=settings.SEMANTIC_CACHE_TOP_K,
            filter_expression=Tag("bucket") == bucket,
        )
        if not hits:
            return None
        hit = hits[0]
        payload = _decode(json.loads(hit["response"]))
        if payload is None:
            return None
        distance = float(hit.get("vector_distance", 0.0))
        key = str(hit.get("key", "unknown"))
        return SemanticHit(
            payload=payload,
            score=1.0 - distance,
            neighbor_id=hashlib.sha256(key.encode("utf-8")).hexdigest()[:12],
        )

    def store(
        self,
        description: str,
        bucket: str,
        payload: dict[str, Any],
        vector: list[float] | None = None,
    ) -> None:
        self._cache.store(
            prompt=description,
            response=json.dumps(_encode(payload), ensure_ascii=False),
            vector=vector,
            filters={"bucket": bucket},
        )

    def get(self, key: str) -> dict[str, Any] | None:
        """Legacy exact read, retained for older tests."""
        raw = self._cache._index.client.get(key)  # noqa: SLF001
        if raw is None:
            return None
        return _decode(json.loads(raw))

    def set(self, key: str, value: dict[str, Any]) -> None:
        """Legacy exact write, retained for older tests."""
        raw = json.dumps(_encode(value), ensure_ascii=False)
        self._cache._index.client.setex(key, self._ttl_s, raw)  # noqa: SLF001


def _build_redis_client(settings: Settings) -> redis.Redis:
    """Build a Redis client whose worst case fits the request budget."""
    timeout_s = settings.CACHE_TIMEOUT_MS / 1000
    return redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=timeout_s,
        socket_timeout=timeout_s,
    )


def _build_semantic_cache(settings: Settings, client: redis.Redis) -> Any:
    from redisvl.extensions.cache.llm import SemanticCache
    from redisvl.utils.vectorize import CustomVectorizer

    from app.services.embeddings import make_custom_vectorizer

    vectorizer: CustomVectorizer = make_custom_vectorizer()
    return SemanticCache(
        name=SEMANTIC_INDEX_NAME,
        redis_client=client,
        vectorizer=vectorizer,
        distance_threshold=settings.SEMANTIC_CACHE_DISTANCE_THRESHOLD,
        ttl=settings.CACHE_TTL_S,
        filterable_fields=[{"name": "bucket", "type": "tag"}],
        refresh_ttl_on_hit=False,
    )


def get_cache() -> Cache | None:
    """Return the process-wide cache, or ``None`` when the cache is unavailable."""
    global _cache, _cache_init_failed
    settings = get_settings()
    if not settings.CACHE_ENABLED or _cache_init_failed:
        return None
    if _cache is None:
        with _cache_lock:
            if _cache is None and not _cache_init_failed:
                if settings.CACHE_BACKEND == "memory":
                    _cache = InMemoryCache(settings.CACHE_TTL_S)
                else:
                    client = _build_redis_client(settings)
                    try:
                        client.ping()
                    except Exception as exc:
                        log.warning("cache_unavailable", operation="ping", error=str(exc))
                    try:
                        _cache = RedisCache(
                            _build_semantic_cache(settings, client), settings.CACHE_TTL_S
                        )
                    except Exception as exc:
                        # A bad key or an unreachable provider must not fail the request.
                        # Disable the cache for this process instead of retrying per call.
                        _warn_unavailable("init", exc)
                        _cache_init_failed = True
                        return None
    return _cache


def reset_cache_state() -> None:
    """Drop the cached client (tests and settings reloads)."""
    global _cache, _cache_init_failed
    with _cache_lock:
        _cache = None
        _cache_init_failed = False
