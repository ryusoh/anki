"""Structural regression test for synchronous `browser_did_search` add-on hooks.

Anki invokes `browser_did_search` synchronously on the Qt UI thread inside
`TableModel._search_inner`. Calling `col.get_card()` or `col.get_note()` in a
loop over `search_context.ids` triggers 1-3 Rust FFI + protobuf + notetype
round-trips per matched row, causing multi-second freezes on large collections.
Every first-party add-on hooking `browser_did_search` must batch via `col.db`.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
IGNORED_DIRS = {
    ".claude",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "node_modules",
    "tests",
    "tools",
}
FORBIDDEN_METHODS = {"get_card", "get_note", "getCard", "getNote"}


def _iter_addon_py_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(REPO_ROOT.rglob("*.py")):
        rel_parts = path.relative_to(REPO_ROOT).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        files.append(path)
    return files


def _uses_browser_did_search(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "browser_did_search":
            return True
        if isinstance(node, ast.Attribute) and node.attr == "browser_did_search":
            return True
        if isinstance(node, ast.ImportFrom):
            if any(alias.name == "browser_did_search" for alias in node.names):
                return True
    return False


def _find_forbidden_calls(tree: ast.AST) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in FORBIDDEN_METHODS
        ):
            hits.append((node.lineno, node.func.attr))
    return hits


def test_browser_did_search_hooks_avoid_per_row_ffi_lookups() -> None:
    """First-party browser_did_search hooks must not call get_card/get_note per row."""
    checked = 0
    offenders: list[str] = []

    for path in _iter_addon_py_files():
        source = path.read_text(encoding="utf-8")
        if "browser_did_search" not in source:
            continue
        tree = ast.parse(source, filename=str(path))
        if not _uses_browser_did_search(tree):
            continue
        checked += 1
        for lineno, attr in _find_forbidden_calls(tree):
            rel = path.relative_to(REPO_ROOT)
            offenders.append(f"{rel}:{lineno} calls .{attr}()")

    assert (
        checked >= 2
    ), "Expected to inspect at least highlight_search_matches and prioritize_front_field_search"
    assert not offenders, (
        "Synchronous browser_did_search hook calls per-row FFI loader "
        "(use batched col.db.all instead): " + ", ".join(offenders)
    )
