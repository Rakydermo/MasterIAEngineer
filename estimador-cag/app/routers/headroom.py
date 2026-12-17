"""Diagnostic endpoint for Headroom token savings."""

import structlog
from fastapi import APIRouter

from app.schemas.headroom import MeasureRequest, MeasureResponse
from app.services.headroom import measure_messages

log = structlog.get_logger()
router = APIRouter(prefix="/api/v1/headroom", tags=["headroom"])


@router.post("/measure", response_model=MeasureResponse)
def measure(request: MeasureRequest) -> MeasureResponse:
    """Measure tokens before/after Headroom; never returns message content."""
    metrics = measure_messages(request.messages, request.model)
    log.info(
        "headroom_measurement",
        model=metrics.model,
        tokens_before=metrics.tokens_before,
        tokens_after=metrics.tokens_after,
        tokens_saved=metrics.tokens_saved,
        offline=metrics.offline,
    )
    return metrics
