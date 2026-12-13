"""Exact-match cache for generated estimations.

The cache is optional: it is only consulted when ``CACHE_ENABLED`` is true, and
every failure is swallowed by the caller so the request can fall back to the
provider.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time
from typing import Any, Protocol

import redis
import structlog

from app.config import Settings, get_settings
from app.schemas.estimation import RESULT_SCHEMA_VERSION

log = structlog.get_logger()

CACHE_KEY_PREFIX = "estimation:v2"
# Bumped when the structured-result contract replaced the text response.
CACHE_PAYLOAD_VERSION = 5

_WHITESPACE = re.compile(r"\s+")

_cache_lock = threading.Lock()
_cache: Cache | None = None
_memory_cache: InMemoryCache | None = None


class Cache(Protocol):
    """Minimal storage contract used by the estimation service."""

    def get(self, key: str) -> dict[str, Any] | None:
        """Return the stored payload for ``key``, or ``None`` on a miss."""

    def set(self, key: str, value: dict[str, Any]) -> None:
        """Store ``value`` under ``key`` until it expires."""


def normalize_description(text: str) -> str:
    """Collapse whitespace so equivalent descriptions share a cache key."""
    return _WHITESPACE.sub(" ", text).strip()


def _default_guardrail_policy_version(prompt_version: str) -> str:
    """Derive the policy version from current settings when no caller supplies it."""
    from app.config import get_settings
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
    """Return the canonical payload shared by the cache key and the log."""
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
    """Derive a deterministic key from everything that shapes the response.

    The key covers the exact payload sent to the provider, the ordered
    deployment list, the prompt version, the result schema version and the
    guardrail policy version, so different decisions cannot share an entry.
    """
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


class InMemoryCache:
    """Process-local cache with TTL, used by tests and single-process runs."""

    def __init__(self, ttl_s: int) -> None:
        self._ttl_s = ttl_s
        self._entries: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= time.monotonic():
                del self._entries[key]
                return None
            return copy.deepcopy(value)

    def set(self, key: str, value: dict[str, Any]) -> None:
        with self._lock:
            self._entries[key] = (
                time.monotonic() + self._ttl_s,
                copy.deepcopy(value),
            )


class RedisCache:
    """Redis-backed cache sharing entries across processes and workers."""

    def __init__(self, client: redis.Redis, ttl_s: int) -> None:
        self._client = client
        self._ttl_s = ttl_s

    def get(self, key: str) -> dict[str, Any] | None:
        raw = self._client.get(key)
        if raw is None:
            return None
        return _decode(json.loads(raw))

    def set(self, key: str, value: dict[str, Any]) -> None:
        payload = json.dumps(_encode(value), ensure_ascii=False)
        self._client.setex(key, self._ttl_s, payload)


def _build_redis_client(settings: Settings) -> redis.Redis:
    """Build a Redis client whose worst case fits the request budget."""
    timeout_s = settings.CACHE_TIMEOUT_MS / 1000
    return redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=timeout_s,
        socket_timeout=timeout_s,
    )


def get_cache() -> Cache | None:
    """Return the process-wide cache, or ``None`` when the cache is disabled."""
    global _cache, _memory_cache
    settings = get_settings()
    if not settings.CACHE_ENABLED:
        return None
    if _cache is None:
        with _cache_lock:
            if _cache is None:
                if settings.CACHE_BACKEND == "memory":
                    _memory_cache = InMemoryCache(settings.CACHE_TTL_S)
                    _cache = _memory_cache
                else:
                    client = _build_redis_client(settings)
                    try:
                        client.ping()
                    except Exception as exc:
                        log.warning("cache_unavailable", operation="ping", error=str(exc))
                    _cache = RedisCache(client, settings.CACHE_TTL_S)
    return _cache


def reset_cache_state() -> None:
    """Drop the cached client (tests and settings reloads)."""
    global _cache
    with _cache_lock:
        _cache = None
