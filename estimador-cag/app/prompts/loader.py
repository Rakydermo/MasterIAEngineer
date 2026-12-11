"""Render the versioned estimation prompt from a typed request.

Templates live next to this module, so resolution does not depend on the
process working directory. Each version is a self-contained directory.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.schemas.estimation import EstimationRequest

DEFAULT_PROMPT_VERSION = "v1"

PROMPTS_ROOT = Path(__file__).resolve().parent / "estimation"


def _environment(version: str) -> Environment:
    """Build a strict Jinja environment for one version directory."""
    root = PROMPTS_ROOT / version
    if not root.is_dir():
        raise FileNotFoundError(f"Unknown prompt version: {version}")
    return Environment(
        loader=FileSystemLoader(str(root)),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )


def render_estimation_prompt(
    request: EstimationRequest, version: str = DEFAULT_PROMPT_VERSION
) -> tuple[str, str]:
    """Return the rendered ``(system, user)`` messages for a request."""
    environment = _environment(version)
    context = {
        "description": request.description,
        "project_type": request.project_type.value,
        "project_type_human": request.project_type.value.replace("_", " "),
        "detail_level": request.detail_level.value,
        "output_format": request.output_format.value,
    }
    system = environment.get_template("system.j2").render(**context).strip()
    user = environment.get_template("user.j2").render(**context).strip()
    return system, user
