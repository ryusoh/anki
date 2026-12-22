"""Tests for tools/validate_harness.py."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
import validate_harness


def _write_skill(
    root: Path,
    name: str,
    *,
    fm_name: str | None = None,
    description: str = "A sufficiently descriptive skill definition",
    body: str = "Run `python3 -m tools.demo` when invoked.",
) -> Path:
    skill_dir = root / ".agents" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    fm = f"---\nname: {fm_name if fm_name is not None else name}\ndescription: {description}\n---\n"
    skill_md.write_text(f"{fm}\n{body}\n", encoding="utf-8")
    return skill_md


def _seed_minimal_repo(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text("# Agents\nKeep concise.\n", encoding="utf-8")
    rules = tmp_path / ".agents" / "rules"
    rules.mkdir(parents=True)
    (rules / "core.md").write_text("Rule line.\n", encoding="utf-8")
    (tmp_path / "tools").mkdir(parents=True)
    (tmp_path / "tools" / "demo.py").write_text("# demo\n", encoding="utf-8")
    _write_skill(tmp_path, "sample")
    return tmp_path


def test_validate_harness_passes_on_valid_repo(tmp_path: Path) -> None:
    repo = _seed_minimal_repo(tmp_path)
    errors, summary = validate_harness.validate_harness(repo, max_always_on_bytes=512)
    assert errors == []
    assert summary["skills"] == 1
    assert summary["scriptRefsChecked"] == 1
    assert summary["alwaysOnBytes"] < 512


def test_validate_harness_catches_always_on_budget_and_skill_errors(tmp_path: Path) -> None:
    repo = _seed_minimal_repo(tmp_path)
    _write_skill(
        repo,
        "broken",
        fm_name="wrong",
        description="short",
        body="Use $ARGUMENTS and `python3 tools/missing.py`.",
    )
    errors, _ = validate_harness.validate_harness(repo, max_always_on_bytes=10)
    joined = "\n".join(errors)
    assert "exceeding cap 10" in joined
    assert "does not match directory" in joined
    assert "description missing or too short" in joined
    assert "$ARGUMENTS" in joined
    assert "tools/missing.py" in joined


def test_validate_harness_missing_skill_md_and_empty_body(tmp_path: Path) -> None:
    repo = _seed_minimal_repo(tmp_path)
    (repo / ".agents" / "skills" / "empty").mkdir(parents=True)
    _write_skill(repo, "nobody", body="")
    errors, _ = validate_harness.validate_harness(repo)
    joined = "\n".join(errors)
    assert "empty: missing SKILL.md" in joined
    assert "nobody/SKILL.md: body is empty" in joined


def test_validate_harness_skips_glob_and_placeholder_refs(tmp_path: Path) -> None:
    repo = _seed_minimal_repo(tmp_path)
    _write_skill(
        repo,
        "refs",
        body=(
            "Run `python3 tools/demo.py`, `python3 tools/*.py`, and " "`python3 tools/<name>.py`."
        ),
    )
    errors, summary = validate_harness.validate_harness(repo)
    assert errors == []
    assert summary["scriptRefsChecked"] == 2


def test_validate_harness_resolves_package_main_module(tmp_path: Path) -> None:
    repo = _seed_minimal_repo(tmp_path)
    pkg = repo / "tools" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__main__.py").write_text("# main\n", encoding="utf-8")
    _write_skill(repo, "pkgskill", body="Run `python3 -m tools.pkg`.")
    errors, summary = validate_harness.validate_harness(repo)
    assert errors == []
    assert summary["scriptRefsChecked"] == 2


def test_check_hooks_json_supports_wrapper_direct_and_rejects_bad_shapes(tmp_path: Path) -> None:
    assert validate_harness.check_hooks_json(tmp_path) == []

    hooks_path = tmp_path / ".agents" / "hooks.json"
    hooks_path.parent.mkdir(parents=True)

    hooks_path.write_text(
        json.dumps(
            {
                "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "echo ok"}]}]},
                "sync-commands": {
                    "PreInvocation": [{"type": "command", "command": "python3 tools/demo.py"}]
                },
            }
        ),
        encoding="utf-8",
    )
    assert validate_harness.check_hooks_json(tmp_path) == []

    hooks_path.write_text("{bad json", encoding="utf-8")
    assert "invalid JSON" in validate_harness.check_hooks_json(tmp_path)[0]

    hooks_path.write_text("[]", encoding="utf-8")
    assert "non-empty JSON object" in validate_harness.check_hooks_json(tmp_path)[0]

    hooks_path.write_text(
        json.dumps(
            {
                "bad-group": "nope",
                "empty-events": {"PreInvocation": []},
                "bad-hook": {
                    "PreInvocation": [
                        {"type": "prompt", "command": "x"},
                        {"type": "command", "command": "   "},
                        "not-a-dict",
                    ]
                },
                "hooks": {"PreToolUse": [{"hooks": []}]},
            }
        ),
        encoding="utf-8",
    )
    joined = "\n".join(validate_harness.check_hooks_json(tmp_path))
    assert "must map to a non-empty event object" in joined
    assert "must be a non-empty list" in joined
    assert "hook type must be 'command'" in joined
    assert "non-empty string" in joined
    assert "hook entry must be an object" in joined
    assert "'hooks' must be a non-empty list" in joined


def test_validate_harness_cli_and_real_repo(tmp_path: Path, capsys) -> None:
    repo = _seed_minimal_repo(tmp_path)
    assert validate_harness.main(["--repo", str(repo), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True

    assert validate_harness.main(["--repo", str(repo), "--max-bytes", "1"]) == 1
    assert "validate_harness FAIL" in capsys.readouterr().err

    real_root = Path(__file__).resolve().parents[1]
    assert validate_harness.main(["--repo", str(real_root)]) == 0
    assert "validate_harness: OK" in capsys.readouterr().out
