from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RESULT_SCHEMA_VERSION = "v1"
OUT_OF_SCOPE_PREFIX = "Out of scope:"

WEEKS_SUM_MISMATCH = "total_duration_weeks does not match the sum of the phases"
COST_SUM_MISMATCH = "total_cost_eur does not match the sum of the phases"
COST_ZERO_WITH_PHASES = "total_cost_eur is zero but phases have costs"
INCOMPLETE_OUT_OF_SCOPE = "total_duration_weeks does not match the phases"


class EstimationTotalsError(ValueError):
    """Coherence failure carrying only numeric diagnostics, never content."""

    def __init__(
        self,
        message: str,
        *,
        cause: str,
        weeks_sum: int,
        total_weeks: int,
        phases_count: int,
        confidence_pct: int,
        marked: bool,
    ) -> None:
        super().__init__(message)
        self.cause = cause
        self.weeks_sum = weeks_sum
        self.total_weeks = total_weeks
        self.phases_count = phases_count
        self.confidence_pct = confidence_pct
        self.marked = marked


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


class Phase(BaseModel):
    """One phase of a structured estimation.

    Ranges are enforced locally, not in the schema sent to the provider:
    Anthropic rejects numeric constraints in the wire JSON Schema.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., description="Short name of the project phase")
    duration_weeks: int = Field(..., description="Estimated duration of the phase in weeks")
    cost_eur: int = Field(..., description="Estimated cost of the phase in EUR")
    confidence_pct: int = Field(..., description="Confidence in the phase estimate, 0 to 100")
    assumptions: list[str] = Field(..., description="Assumptions behind the phase estimate")

    @field_validator("duration_weeks")
    @classmethod
    def duration_in_range(cls, value: int) -> int:
        if not 1 <= value <= 52:
            raise ValueError("duration_weeks must be between 1 and 52")
        return value

    @field_validator("cost_eur")
    @classmethod
    def cost_is_non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("cost_eur must be non-negative")
        return value

    @field_validator("confidence_pct")
    @classmethod
    def confidence_in_range(cls, value: int) -> int:
        if not 0 <= value <= 100:
            raise ValueError("confidence_pct must be between 0 and 100")
        return value


class EstimationResult(BaseModel):
    """Structured estimation returned by the service and consumed by the UI."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., description="Short narrative summary of the estimation")
    total_duration_weeks: int = Field(..., description="Estimated total duration in weeks")
    total_cost_eur: int = Field(..., description="Estimated total cost in EUR")
    confidence_pct: int = Field(..., description="Overall confidence, 0 to 100")
    phases: list[Phase] = Field(..., description="Breakdown of the project into phases")

    @field_validator("total_duration_weeks")
    @classmethod
    def total_weeks_are_valid(cls, value: int) -> int:
        if value < 0:
            raise ValueError("total_duration_weeks must be non-negative")
        return value

    @field_validator("total_cost_eur")
    @classmethod
    def total_cost_is_non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("total_cost_eur must be non-negative")
        return value

    @field_validator("confidence_pct")
    @classmethod
    def confidence_in_range(cls, value: int) -> int:
        if not 0 <= value <= 100:
            raise ValueError("confidence_pct must be between 0 and 100")
        return value

    @model_validator(mode="after")
    def totals_match_sum_of_phases(self) -> "EstimationResult":
        marked = self.summary.startswith(OUT_OF_SCOPE_PREFIX)
        safe_shape = (
            marked
            and self.confidence_pct == 0
            and not self.phases
            and self.total_duration_weeks == 0
            and self.total_cost_eur == 0
        )
        if safe_shape:
            return self
        weeks = sum(phase.duration_weeks for phase in self.phases)
        diagnostics = {
            "weeks_sum": weeks,
            "total_weeks": self.total_duration_weeks,
            "phases_count": len(self.phases),
            "confidence_pct": self.confidence_pct,
            "marked": marked,
        }
        if (
            marked
            or self.confidence_pct == 0
            or not self.phases
            or self.total_duration_weeks == 0
        ):
            raise EstimationTotalsError(
                INCOMPLETE_OUT_OF_SCOPE, cause="out_of_scope_shape", **diagnostics
            )
        if abs(weeks - self.total_duration_weeks) > 1:
            raise EstimationTotalsError(
                WEEKS_SUM_MISMATCH, cause="weeks_sum", **diagnostics
            )
        cost = sum(phase.cost_eur for phase in self.phases)
        if self.total_cost_eur == 0:
            if any(phase.cost_eur for phase in self.phases):
                raise EstimationTotalsError(
                    COST_ZERO_WITH_PHASES, cause="cost_zero", **diagnostics
                )
        elif abs(cost - self.total_cost_eur) / self.total_cost_eur > 0.05:
            raise EstimationTotalsError(
                COST_SUM_MISMATCH, cause="cost_sum", **diagnostics
            )
        return self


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
    """Public HTTP response: validated result and the version of the prompt used."""

    result: EstimationResult = Field(..., description="Validated structured estimation")
    prompt_version: str = Field(..., description="Version of the prompt template used")
