"""Tests for the prompt compiler: rendering, strictness and versioning."""

import hashlib
import shutil

import pytest
from jinja2 import UndefinedError

from app import prompts
from app.prompts import loader
from app.schemas.estimation import (
    DetailLevel,
    OutputFormat,
)
from tests.helpers import DESCRIPTION, make_request


def test_v1_golden_render() -> None:
    system, user = loader.render_estimation_prompt(make_request(), version="v1")

    assert user == (
        "<project_description>\n" + DESCRIPTION + "\n</project_description>"
    )
    assert (
        hashlib.sha256(system.encode("utf-8")).hexdigest()
        == "50a8331988e693b5d337206d39e350976db736c526e6a4b1a7e11c0265474bc3"
    )


def test_v2_golden_render() -> None:
    system, user = loader.render_estimation_prompt(make_request(), version="v2")

    assert user == (
        "<project_description>\n" + DESCRIPTION + "\n</project_description>"
    )
    assert (
        hashlib.sha256(system.encode("utf-8")).hexdigest()
        == "1169c39d2d29df29f119c44c1d761d056c4feb02b3e4f3f3fa7c6353d01ac1c2"
    )


def test_v3_golden_render() -> None:
    system, user = loader.render_estimation_prompt(make_request())

    assert user == (
        "<project_description>\n" + DESCRIPTION + "\n</project_description>"
    )
    assert (
        hashlib.sha256(system.encode("utf-8")).hexdigest()
        == "04bd9f658d1a315e43a62e03e61ea6acb549b37d7b40e29dda06cade5b5a8d85"
    )


def test_v3_contains_scope_and_safe_example() -> None:
    system, _ = loader.render_estimation_prompt(make_request(), version="v3")

    assert "Do not use general knowledge to invent" in system
    assert 'summary": "Out of scope:' in system
    assert '"total_cost_eur": 0' in system
    assert "Delimiters reduce risk but do not prevent prompt injection" in system


@pytest.mark.parametrize(
    "output_format, fragment",
    [
        (OutputFormat.PHASES_TABLE, "Use the `phases` array for the phase breakdown"),
        (OutputFormat.LINE_ITEMS, "Use one entry in `phases` per line item"),
        (OutputFormat.NARRATIVE, "Put the narrative estimation in `summary`"),
    ],
)
def test_output_format_selects_one_branch(output_format, fragment) -> None:
    system, _ = loader.render_estimation_prompt(
        make_request(output_format=output_format)
    )

    assert fragment in system


@pytest.mark.parametrize(
    "detail_level, fragment",
    [
        (DetailLevel.SUMMARY, "Group the work into a few high-level phases"),
        (DetailLevel.MEDIUM, "Give a moderate breakdown with individual figures"),
        (DetailLevel.DETAILED, "Give a thorough breakdown: assumptions for every phase"),
    ],
)
def test_detail_level_selects_one_branch(detail_level, fragment) -> None:
    system, _ = loader.render_estimation_prompt(make_request(detail_level=detail_level))

    assert fragment in system


def test_examples_are_included_once() -> None:
    system, _ = loader.render_estimation_prompt(make_request())

    assert "<reference_estimations>" in system
    assert system.count("--- EXAMPLE ") == 2
    assert "duration_weeks" in system


def test_v1_examples_remain_intact() -> None:
    system, _ = loader.render_estimation_prompt(make_request(), version="v1")

    assert system.count("--- EXAMPLE ") == 3
    assert "| Task | Hours | Cost (EUR) |" in system


def test_missing_variable_fails_loudly(monkeypatch, tmp_path) -> None:
    version_dir = tmp_path / "v2"
    version_dir.mkdir()
    (version_dir / "system.j2").write_text("{{ missing }}", encoding="utf-8")
    (version_dir / "user.j2").write_text("{{ description }}", encoding="utf-8")
    monkeypatch.setattr(loader, "PROMPTS_ROOT", tmp_path)

    with pytest.raises(UndefinedError):
        loader.render_estimation_prompt(make_request(), version="v2")


def test_version_can_be_selected_without_changing_code(monkeypatch, tmp_path) -> None:
    shutil.copytree(loader.PROMPTS_ROOT / "v1", tmp_path / "v1")
    shutil.copytree(loader.PROMPTS_ROOT / "v2", tmp_path / "v2")
    v2_system = tmp_path / "v2" / "system.j2"
    v2_system.write_text(
        v2_system.read_text(encoding="utf-8") + "\nV2 MARKER\n", encoding="utf-8"
    )
    monkeypatch.setattr(loader, "PROMPTS_ROOT", tmp_path)

    system, _ = loader.render_estimation_prompt(make_request(), version="v2")

    assert "V2 MARKER" in system


def test_render_is_independent_of_the_working_directory(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)

    assert loader.render_estimation_prompt(make_request()) == (
        loader.render_estimation_prompt(make_request())
    )


def test_prompts_package_is_importable() -> None:
    assert prompts.__name__ == "app.prompts"
    assert loader.DEFAULT_PROMPT_VERSION == "v3"
