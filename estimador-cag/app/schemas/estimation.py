from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class ProjectType(StrEnum):
    MOBILE_APP = "mobile_app"
    WEB_SAAS = "web_saas"
    INTERNAL_TOOL = "internal_tool"
    DATA_PIPELINE = "data_pipeline"


class DetailLevel(StrEnum):
    SUMMARY = "summary"
    MEDIUM = "medium"
    DETAILED = "detailed"


class OutputFormat(StrEnum):
    PHASES_TABLE = "phases_table"
    LINE_ITEMS = "line_items"
    NARRATIVE = "narrative"


class EstimationRequest(BaseModel):
    """Typed contract between the form client and the estimation service."""

    description: str = Field(
        ...,
        min_length=20,
        max_length=2000,
        description="Project description supplied by the user",
    )
    project_type: ProjectType
    detail_level: DetailLevel
    output_format: OutputFormat

    @field_validator("description")
    @classmethod
    def reject_blank_description(cls, value: str) -> str:
        """Reject descriptions made only of whitespace."""
        if not value.strip():
            raise ValueError("description must contain non-whitespace characters")
        return value


class TokenUsage(BaseModel):
    """Token consumption details from the LLM call."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float | None = Field(
        default=None,
        description="Estimated cost in USD; null when the pricing table does not know the model",
    )


class EstimationResponse(BaseModel):
    """Public HTTP response: generated text and the version of the prompt used."""

    text: str = Field(..., description="Generated software estimation in markdown")
    prompt_version: str = Field(..., description="Version of the prompt template used")
