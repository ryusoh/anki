"""Tests for tools/check_jsdom_pin.mjs — the Node >= 24.9 guard for jsdom."""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "tools" / "check_jsdom_pin.mjs"


def _run_with_version(version):
    return subprocess.run(["node", str(SCRIPT), version], capture_output=True, text=True)


def test_current_node_runtime_passes_the_guard():
    result = subprocess.run(["node", str(SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, f"guard rejects current Node runtime: {result.stderr}"


def test_supported_node_versions_pass():
    for ok in ("24.9.0", "24.9", "24.24.0", "26.3.0"):
        result = _run_with_version(ok)
        assert result.returncode == 0, f"guard rejected supported Node {ok!r}: {result.stderr}"


def test_older_or_invalid_node_versions_fail_with_explanation():
    for bad in ("22.18.0", "24.8.9", "invalid"):
        result = _run_with_version(bad)
        assert result.returncode == 1, f"guard accepted Node {bad!r}"
        assert "docs/js-testing.md" in result.stderr
