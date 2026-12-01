"""Pure presentation helpers shared by the Streamlit UI and its tests."""

from __future__ import annotations

from typing import Any

DEFAULT_MODE = "SSE"
MODES = ("SSE", "JSON")


def request_payload(transcription: str) -> dict[str, str]:
    """Build the only body the service accepts: no conversation history."""
    return {"transcription": transcription}


def cache_badge(cache_hit: bool | None) -> str:
    """Return the visible cache marker."""
    return "HIT" if cache_hit else "MISS"


def cost_text(cost_usd: float | None) -> str:
    """Render a missing price without breaking the response card."""
    return "no disponible" if cost_usd is None else f"${cost_usd:.6f}"


def duration_text(duration_ms: float | None) -> str:
    """Render the last call latency, or its absence."""
    return "no disponible" if duration_ms is None else f"{duration_ms:.0f} ms"


def last_call_text(last: dict[str, Any] | None) -> str:
    """Summarize the last completed estimation for the sidebar."""
    if not last:
        return "Sin llamadas aún"
    usage = last.get("usage") or {}
    return (
        f"{last.get('provider', '?')}/{last.get('model', '?')} · "
        f"tokens {usage.get('input_tokens', 0)}/{usage.get('output_tokens', 0)} · "
        f"tiempo {duration_text(last.get('duration_ms'))}"
    )


def metadata_text(
    *,
    cache_hit: bool | None,
    model: str,
    provider: str,
    usage: dict[str, Any],
    request_id: str | None,
) -> str:
    """Build the metadata caption shown under every estimation."""
    input_tokens = usage.get("input_tokens", 0)
    output_tokens = usage.get("output_tokens", 0)
    return (
        f"**{cache_badge(cache_hit)}** · {provider}/{model} · "
        f"tokens {input_tokens}/{output_tokens} · "
        f"coste {cost_text(usage.get('cost_usd'))} · "
        f"request_id `{request_id or 'desconocido'}`"
    )


def is_complete(has_done: bool, has_error: bool) -> bool:
    """Only complete estimations may be stored in the visible history."""
    return has_done and not has_error


def new_metrics() -> dict[str, int | float]:
    """Return the per-session counters."""
    return {
        "requests": 0,
        "hits": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": 0.0,
    }


def record_estimation(
    metrics: dict[str, int | float],
    *,
    cache_hit: bool,
    usage: dict[str, Any],
) -> dict[str, int | float]:
    """Return updated session counters after one completed estimation."""
    updated = dict(metrics)
    updated["requests"] = int(updated["requests"]) + 1
    updated["hits"] = int(updated["hits"]) + int(cache_hit)
    updated["input_tokens"] = int(updated["input_tokens"]) + int(
        usage.get("input_tokens", 0)
    )
    updated["output_tokens"] = int(updated["output_tokens"]) + int(
        usage.get("output_tokens", 0)
    )
    cost = usage.get("cost_usd")
    updated["cost_usd"] = float(updated["cost_usd"]) + (float(cost) if cost else 0.0)
    return updated
