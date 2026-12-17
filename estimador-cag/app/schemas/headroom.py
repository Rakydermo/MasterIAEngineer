"""Schemas for the Headroom token-measurement endpoint."""

from typing import Any

from pydantic import BaseModel, Field


class MeasureRequest(BaseModel):
    """Messages to measure, in OpenAI/Anthropic message-dict form."""

    messages: list[dict[str, Any]] = Field(min_length=1)
    model: str = "claude-haiku-4-5"


class MeasureResponse(BaseModel):
    """Compression metrics only; never echoes message content."""

    model: str
    tokens_before: int
    tokens_after: int
    tokens_saved: int
    compression_ratio: float
    transforms_applied: list[str]
    offline: bool
