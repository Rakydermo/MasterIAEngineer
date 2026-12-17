"""Isolated Headroom measurement for LLM-bound message payloads.

This module does NOT touch the estimation pipeline. It exists to measure how
many input tokens Headroom would save for a payload before deciding whether to
wire compression into a provider call. Headroom leaves user messages intact by
default and compresses tool/assistant messages, so estimation prompts (system +
user only) are not valid compression targets here.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any

from headroom import compress

from app.schemas.headroom import MeasureResponse

# Sandbox/CI: block update checks, model and pricing downloads, and the beacon.
os.environ.setdefault("HEADROOM_OFFLINE", "1")


def measure_messages(
    messages: Sequence[dict[str, Any]], model: str = "claude-haiku-4-5"
) -> MeasureResponse:
    """Return token counts before/after Headroom compresses a message payload.

    No message content is logged or echoed: only numeric metrics and the names
    of the transforms Headroom applied.
    """
    result = compress(list(messages), model=model)
    return MeasureResponse(
        model=model,
        tokens_before=result.tokens_before,
        tokens_after=result.tokens_after,
        tokens_saved=result.tokens_saved,
        compression_ratio=result.compression_ratio,
        transforms_applied=[str(name) for name in result.transforms_applied],
        offline=os.environ.get("HEADROOM_OFFLINE", "0") not in ("0", "false", "False"),
    )
