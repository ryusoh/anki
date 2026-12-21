"""Guard against silently shadowed duplicate ``def test_*`` definitions.

``pyproject.toml`` ignores ``F811`` under ``**/tests/**`` so tests can re-import
fixtures without noise. That also hides accidental duplicate test function names,
where Python silently replaces the earlier test body with the later one.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = frozenset(
    {'.venv', 'venv', 'node_modules', '.claude', '_vendor', '_vendor_legacy', 'libaddon'}
)


def _iter_test_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob('test_*.py')):
        rel_parts = path.relative_to(ROOT).parts
        if any(part in EXCLUDED_PARTS for part in rel_parts):
            continue
        files.append(path)
    return files


def _find_duplicates_in_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    rel = path.relative_to(ROOT)
    duplicates: list[str] = []

    top_seen: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            'test_'
        ):
            if node.name in top_seen:
                duplicates.append(
                    f'{rel}: {node.name} (lines {top_seen[node.name]}, {node.lineno})'
                )
            else:
                top_seen[node.name] = node.lineno
        elif isinstance(node, ast.ClassDef):
            method_seen: dict[str, int] = {}
            for item in node.body:
                if isinstance(
                    item, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and item.name.startswith('test_'):
                    if item.name in method_seen:
                        duplicates.append(
                            f'{rel}: {node.name}.{item.name} '
                            f'(lines {method_seen[item.name]}, {item.lineno})'
                        )
                    else:
                        method_seen[item.name] = item.lineno

    return duplicates


def test_no_duplicate_test_definitions() -> None:
    duplicates: list[str] = []
    for path in _iter_test_files():
        duplicates.extend(_find_duplicates_in_file(path))
    assert not duplicates, 'Shadowed duplicate test definitions found:\n' + '\n'.join(duplicates)
