"""Tests for deterministic documentation moves and repository validation."""

from __future__ import annotations

import subprocess
from pathlib import Path

import doc_structure
import pytest


def _write(root: Path, relative: str, content: str = "# Document\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _init_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    _write(root, "docs/README.md", "# Docs\n")


def test_move_rewrites_links_and_literal_paths_without_touching_urls(
    tmp_path: Path,
) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/old-name.md", "# Old\n")
    _write(tmp_path, "docs/README.md", "# Docs\n[Old](old-name.md)\n")
    _write(
        tmp_path,
        "docs/research/note.md",
        "[Old](../old-name.md#contract) and old-name.md\n",
    )
    _write(
        tmp_path,
        "AGENTS.md",
        "docs/old-name.md\nold-name.md\nhttps://example.com/docs/old-name.md\n",
    )

    changed = doc_structure.move_document(
        tmp_path, "docs/old-name.md", "docs/research/new-name.md", apply=True
    )

    assert not (tmp_path / "docs/old-name.md").exists()
    assert (tmp_path / "docs/research/new-name.md").is_file()
    assert (tmp_path / "docs/README.md").read_text() == ("# Docs\n[Old](research/new-name.md)\n")
    research = (tmp_path / "docs/research/note.md").read_text()
    assert "[Old](new-name.md#contract)" in research
    assert "new-name.md" in research
    agents = (tmp_path / "AGENTS.md").read_text()
    assert "docs/research/new-name.md" in agents
    assert "https://example.com/docs/old-name.md" in agents
    assert set(changed) == {"AGENTS.md", "docs/README.md", "docs/research/note.md"}
    assert doc_structure.check(tmp_path) == []


def test_move_defaults_to_dry_run(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/old-name.md")
    original = _write(tmp_path, "AGENTS.md", "docs/old-name.md\n").read_text()

    changed = doc_structure.move_document(tmp_path, "docs/old-name.md", "docs/research/new-name.md")

    assert changed["AGENTS.md"] == "docs/research/new-name.md\n"
    assert (tmp_path / "docs/old-name.md").is_file()
    assert not (tmp_path / "docs/research/new-name.md").exists()
    assert (tmp_path / "AGENTS.md").read_text() == original


def test_move_rejects_missing_source_collision_and_invalid_name(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/existing.md")
    _write(tmp_path, "docs/other.md")

    with pytest.raises(ValueError, match="source document does not exist"):
        doc_structure.move_document(tmp_path, "docs/missing.md", "docs/new.md")
    with pytest.raises(ValueError, match="destination already exists"):
        doc_structure.move_document(tmp_path, "docs/existing.md", "docs/other.md")
    with pytest.raises(ValueError, match="kebab-case"):
        doc_structure.move_document(tmp_path, "docs/existing.md", "docs/bad_name.md")
    with pytest.raises(ValueError, match="unexpected documentation subdirectory"):
        doc_structure.move_document(tmp_path, "docs/existing.md", "docs/drafts/topic.md")


def test_check_accepts_valid_structure_and_ignores_archive_and_generated_links(
    tmp_path: Path,
) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/example-doc.md")
    _write(
        tmp_path,
        "docs/research/note.md",
        "[Missing](missing.md)\nA required repo `file://` link is historical prose.\n",
    )
    _write(tmp_path, ".claude/commands/example.md", "[Missing](../missing.md)\n")
    _write(
        tmp_path,
        "docs/README.md",
        '# Docs\n[Example](example-doc.md)\n[External](https://example.com/example-doc.md)\n',
    )

    assert doc_structure.check(tmp_path) == []


def test_check_reports_broken_links_and_machine_specific_file_links(
    tmp_path: Path,
) -> None:
    _init_repo(tmp_path)
    _write(
        tmp_path,
        "docs/README.md",
        "# Docs\n[missing](missing.md)\n[local](file:///tmp/example.md)\n",
    )

    errors = doc_structure.check(tmp_path)

    assert any("broken Markdown link missing.md" in error for error in errors)
    assert any("file:// links are not portable" in error for error in errors)


def test_check_enforces_structure_and_optional_readme_coverage(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/bad_name.md")
    _write(tmp_path, "docs/unknown/topic.md")

    errors = doc_structure.check(tmp_path)

    assert any(
        "docs/bad_name.md: filename must be lowercase kebab-case" in error for error in errors
    )
    assert any(
        "docs/unknown/topic.md: unexpected documentation subdirectory" in error for error in errors
    )

    original = doc_structure.REQUIRE_INDEX
    doc_structure.REQUIRE_INDEX = True
    try:
        (tmp_path / "docs/README.md").unlink()
        indexed = doc_structure.check(tmp_path)
        assert any("docs/README.md: missing documentation index" in e for e in indexed)
        _write(tmp_path, "docs/linked.md")
        _write(
            tmp_path,
            "docs/README.md",
            '# Docs\n[Linked](linked.md)\n[Bad](bad_name.md)\n[Topic](unknown/topic.md)\n',
        )
        covered = doc_structure.check(tmp_path)
        assert not any("living doc is not indexed" in error for error in covered)
    finally:
        doc_structure.REQUIRE_INDEX = original


def test_main_check_and_move_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _init_repo(tmp_path)
    _write(tmp_path, "docs/old-name.md")

    assert doc_structure.main(["check"], root=tmp_path) == 1
    assert "docs-check:" in capsys.readouterr().out
    assert (
        doc_structure.main(["move", "docs/old-name.md", "docs/research/new-name.md"], root=tmp_path)
        == 0
    )
    output = capsys.readouterr().out
    assert "DRY-RUN docs/old-name.md -> docs/research/new-name.md" in output
    assert "No files written" in output


def test_main_rejects_invalid_move(tmp_path: Path) -> None:
    _init_repo(tmp_path)

    with pytest.raises(SystemExit):
        doc_structure.main(["move", "docs/missing.md", "docs/research/new.md"], root=tmp_path)
