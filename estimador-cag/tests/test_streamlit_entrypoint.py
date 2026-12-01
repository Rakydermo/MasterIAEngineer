"""The root entry point must be a thin shim over the single render function."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "streamlit_app.py"
APP = ROOT / "frontend" / "app.py"


def test_entry_point_exists_at_project_root() -> None:
    assert ENTRY.is_file()


def test_entry_point_only_delegates_to_render() -> None:
    source = ENTRY.read_text(encoding="utf-8")
    tree = ast.parse(source)
    body = [
        node
        for node in tree.body
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
    ]

    assert any(
        isinstance(node, ast.ImportFrom) and node.module == "frontend.app"
        for node in body
    )
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "render"
        for node in ast.walk(tree)
    )
    assert not any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        for node in tree.body
    )
    assert "httpx" not in source
    assert "st." not in source


def test_old_entry_point_exposes_render() -> None:
    pytest.importorskip("streamlit")
    from frontend import app

    assert callable(app.render)
