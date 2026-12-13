"""Regression guard: scoped Python targets run tools through the repo's venv.

`make typecheck-addon` invoked a bare `mypy`. Make recipes do not put
`.venv/bin` on PATH — the repo's quality targets all run `$(PYTHON) -m <tool>`,
and `$(PYTHON)` resolves to `.venv/bin/python3` when the venv exists. On a
machine where mypy is installed only in `.venv`, the scoped command failed with
``mypy: command not found``: exactly the command the debug-* skills tell an
agent to run after a fix. Pin the invocation style for the scoped targets and
ban bare dev-tool calls in recipes.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MAKEFILE = REPO_ROOT / "Makefile"

# A recipe line whose command is a bare dev tool (the venv is not on PATH).
BARE_PY_TOOL_RE = re.compile(
    r"(?m)^\t\s*@?(?:mypy|dmypy|pytest|ruff|black|bandit|xenon|import-linter)\b"
)


def _recipe(target: str) -> str:
    """Return the tab-indented recipe lines of *target* (continuations included)."""
    recipe: list[str] = []
    in_target = False
    for line in MAKEFILE.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{target}:"):
            in_target = True
            continue
        if not in_target:
            continue
        if line.startswith("\t"):
            recipe.append(line)
        elif line.strip():
            break
    assert recipe, f"target {target!r} has no recipe"
    return "\n".join(recipe)


def test_no_bare_python_tool_invocations():
    text = MAKEFILE.read_text(encoding="utf-8")
    offenders = [m.group(0).strip() for m in BARE_PY_TOOL_RE.finditer(text)]
    assert not offenders, f"run dev tools via $(PYTHON) -m, not bare commands: {offenders}"


def test_scoped_python_targets_use_venv_python():
    assert "$(PYTHON) -m pytest" in _recipe("test-py")
    assert "$(PYTHON) -m pytest" in _recipe("test-addon")
    assert "$(PYTHON) -m mypy" in _recipe("typecheck-addon")
