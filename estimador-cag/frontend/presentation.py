"""Pure helpers shared by the form UI and its tests."""

from __future__ import annotations

from typing import Any

PROJECT_TYPES = (
    ("mobile_app", "Aplicación móvil"),
    ("web_saas", "SaaS web"),
    ("internal_tool", "Herramienta interna"),
    ("data_pipeline", "Pipeline de datos"),
)

DETAIL_LEVELS = (
    ("summary", "Resumen"),
    ("medium", "Medio"),
    ("detailed", "Detallado"),
)

OUTPUT_FORMATS = (
    ("phases_table", "Tabla de fases"),
    ("line_items", "Partidas"),
    ("narrative", "Narrativa"),
)

OUT_OF_SCOPE_PREFIX = "Out of scope:"

PHASE_COLUMNS = {
    "Fase": "name",
    "Semanas": "duration_weeks",
    "Coste (EUR)": "cost_eur",
    "Confianza (%)": "confidence_pct",
}


def request_payload(
    description: str,
    project_type: str,
    detail_level: str,
    output_format: str,
) -> dict[str, str]:
    """Build the only body the service accepts: no conversation history."""
    return {
        "description": description,
        "project_type": project_type,
        "detail_level": detail_level,
        "output_format": output_format,
    }


def value_from_label(options: tuple[tuple[str, str], ...], label: str) -> str:
    """Translate a visible label back to its enum value."""
    return next(value for value, text in options if text == label)


def result_caption(prompt_version: str | None) -> str:
    """Explain the only metadata the response carries."""
    if not prompt_version:
        return "Versión del prompt no disponible"
    return f"Versión del prompt: `{prompt_version}`"


def error_text(detail: str, request_id: str | None) -> str:
    """Render a service error without inventing detail."""
    suffix = f" (request_id: {request_id or 'desconocido'})"
    return detail + suffix


def result_from_response(body: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Read the public contract: a validated object, never reconstructed text."""
    result = body.get("result")
    return (result if isinstance(result, dict) else None), body.get("prompt_version")


def phase_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Project only the phase fields the UI shows; compute no totals locally."""
    rows: list[dict[str, Any]] = []
    for phase in result.get("phases", []):
        if not isinstance(phase, dict):
            continue
        rows.append({label: phase.get(key) for label, key in PHASE_COLUMNS.items()})
    return rows


def summary_text(result: dict[str, Any]) -> str:
    """Return the summary authored by the model, or an empty string."""
    return str(result.get("summary") or "")


def is_out_of_scope_result(result: dict[str, Any]) -> bool:
    """Whether the service returned its explicit safe out-of-scope shape."""
    return (
        summary_text(result).startswith(OUT_OF_SCOPE_PREFIX)
        and result.get("confidence_pct") == 0
        and not result.get("phases")
        and result.get("total_duration_weeks") == 0
        and result.get("total_cost_eur") == 0
    )
