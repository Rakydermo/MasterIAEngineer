"""Read-only payload describing the static CAG context used by estimations."""

from pydantic import BaseModel


class ContextExample(BaseModel):
    """One few-shot estimation injected into the system prompt."""

    meeting_summary: str
    estimation: str


class ContextResponse(BaseModel):
    """Active estimator prompt and the examples that feed it."""

    system_prompt: str
    examples: list[ContextExample]
