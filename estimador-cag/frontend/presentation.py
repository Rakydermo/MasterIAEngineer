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


def text_from_response(body: dict[str, Any]) -> tuple[str, str | None]:
    """Read the public contract, tolerating an older response without version."""
    return str(body.get("text", "")), body.get("prompt_version")
