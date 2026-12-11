from enum import Enum

from app.schemas.estimation import (
    DetailLevel,
    EstimationRequest,
    OutputFormat,
    ProjectType,
)

DESCRIPTION = "A web platform for managing warehouse inventory with alerts"


def make_request(**overrides) -> EstimationRequest:
    values = {
        "description": DESCRIPTION,
        "project_type": ProjectType.WEB_SAAS,
        "detail_level": DetailLevel.MEDIUM,
        "output_format": OutputFormat.PHASES_TABLE,
    }
    values.update(overrides)
    return EstimationRequest(**values)


def make_payload(**overrides) -> dict[str, str]:
    """Build a JSON payload without validating it, so invalid cases can be sent."""
    values = {
        "description": DESCRIPTION,
        "project_type": ProjectType.WEB_SAAS.value,
        "detail_level": DetailLevel.MEDIUM.value,
        "output_format": OutputFormat.PHASES_TABLE.value,
    }
    values.update(
        {
            key: value.value if isinstance(value, Enum) else value
            for key, value in overrides.items()
        }
    )
    return values
