"""Tests for tools.task_harness state ledger in anki."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from task_harness import (
    GateItem,
    TaskState,
    load_state,
    main,
    parse_work_orders,
    save_state,
)

SAMPLE_MARKDOWN = """
# Action Items

### Work Order 1: First item
- **File**: `src/first.py`
- **Tag**: `[trivial]`
- **Find**: `old_func()`
- **Change**: Replace with `new_func()`
- **Verify**: `pytest tests/test_first.py`

### Work Order 2: Second item to skip
- **Files**: `src/second.py`, `src/helper.py`
- **Tag**: `[skip]`
- **Find**: `complex_logic()`
- **Change**: Hand off to human
- **Verify**: `make verify`

### Work Order 3: Third item
- **File**: `src/third.py`
- **Tag**: `[low]`
- **Find**: `target_line`
- **Change**: Update target line
- **Verify**: `pytest tests/test_third.py`
"""


def test_parse_work_orders() -> None:
    state = parse_work_orders(SAMPLE_MARKDOWN, source_doc="docs/task.md")
    assert state.total_gates == 3
    assert state.task_id == "task"
    assert state.gates[0].number == 1
    assert state.gates[0].title == "First item"
    assert state.gates[0].tag == "trivial"
    assert state.gates[0].file == "src/first.py"
    assert state.gates[0].status == "PENDING"
    assert state.gates[0].verification == "pytest tests/test_first.py"

    assert state.gates[1].number == 2
    assert state.gates[1].tag == "skip"
    assert state.gates[1].status == "SKIPPED"
    assert state.mounts is not None
    assert "src" in state.mounts
    assert "src/first.py" in state.mounts["src"]


def test_save_and_load_state(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    state = TaskState(
        task_id="test-task",
        source_doc="test.md",
        total_gates=1,
        current_gate_index=0,
        gates=[
            GateItem(
                id="gate-1",
                number=1,
                title="Title",
                tag="low",
                file="test.py",
                status="PENDING",
            )
        ],
        mounts={"root": ["test.py"]},
    )
    save_state(state, state_file)
    assert state_file.is_file()

    loaded = load_state(state_file)
    assert loaded.task_id == "test-task"
    assert len(loaded.gates) == 1
    assert loaded.gates[0].title == "Title"
    assert loaded.mounts == {"root": ["test.py"]}


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        text=True,
    ).strip()


def commit(repo: Path, *paths: str) -> str:
    for name in paths:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write("value = 1\n")
    git(repo, "add", "--", *paths)
    git(repo, "commit", "-qm", "fixture")
    return git(repo, "rev-parse", "HEAD")


def test_cli_lifecycle(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    # 1. init
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)])
    assert ret == 0
    capsys.readouterr()

    # 2. current
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "current"])
    assert ret == 0
    captured = capsys.readouterr()
    current_json = json.loads(captured.out)
    assert current_json["number"] == 1
    assert current_json["status"] == "PENDING"

    git(tmp_path, "init", "-q")
    first = commit(tmp_path, "src/first.py")
    # 3. record-commit for gate 1
    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "record-commit", "1", first[:10]]
    )
    assert ret == 0
    capsys.readouterr()

    assert load_state(state_file).gates[0].commit == first

    # 4. current should now be gate 3 (since gate 2 is SKIPPED)
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "current"])
    assert ret == 0
    captured = capsys.readouterr()
    current_json = json.loads(captured.out)
    assert current_json["number"] == 3

    # 5. verify-all should fail before gate 3 is done
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "verify-all"])
    assert ret == 1
    capsys.readouterr()

    # 6. record-commit for gate 3
    ret = main(
        [
            "--repo",
            str(tmp_path),
            "--state-file",
            str(state_file),
            "record-commit",
            "3",
            commit(tmp_path, "src/third.py"),
        ]
    )
    assert ret == 0
    capsys.readouterr()

    # 7. verify-all should now pass
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "verify-all"])
    assert ret == 0
    capsys.readouterr()

    # 8. status check
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "status"])
    assert ret == 0
    status_out = capsys.readouterr().out
    assert "2/3 done, 1 skipped, 0 pending" in status_out


def test_render_worker_prompt(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    main(["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)])
    capsys.readouterr()

    ret = main(
        ["--repo", str(tmp_path), "--state-file", str(state_file), "render-worker-prompt", "1"]
    )
    assert ret == 0
    prompt = capsys.readouterr().out
    assert "Work Order Execution Task: Gate 1" in prompt
    assert "src/first.py" in prompt
    assert "pytest tests/test_first.py" in prompt
    assert "Scoped Toolset (OCS Routing)" in prompt
    assert "ruff (lint)" in prompt


def test_reconcile_state(tmp_path: Path, capsys) -> None:
    doc_path = tmp_path / "orders.md"
    doc_path.write_text(SAMPLE_MARKDOWN, encoding="utf-8")
    state_file = tmp_path / "state.json"

    main(["--repo", str(tmp_path), "--state-file", str(state_file), "init", str(doc_path)])
    capsys.readouterr()

    # Reconcile when uncommitted
    ret = main(["--repo", str(tmp_path), "--state-file", str(state_file), "reconcile"])
    assert ret == 0
    summary = capsys.readouterr().out
    assert "0/3 DONE, 1 SKIPPED, 2 PENDING" in summary
    assert "Program Counter -> Gate 1" in summary


def setup_task(repo: Path) -> list[str]:
    git(repo, "init", "-q")
    commit(repo, "tests/check.py")
    (repo / "orders.md").write_text(
        "### Work Order 1: Enforce result\n"
        "- **Files:** `src/a.py`, `src/b.py`\n"
        "- **Accept:** Handle empty input\n"
        "- **Verify:** `pytest tests`\n"
        "- **Protected:** `tests`\n",
        encoding="utf-8",
    )
    args = ["--repo", str(repo), "--state-file", str(repo / "state.json")]
    assert main(args + ["init", "orders.md"]) == 0
    return args


def test_commit_must_be_reachable_scoped_and_preserve_tests(tmp_path: Path) -> None:
    args = setup_task(tmp_path)
    unrelated = commit(tmp_path, "src/other.py")
    weakened = commit(tmp_path, "src/a.py", "tests/check.py")
    assert main(args + ["record-commit", "1", weakened]) == 1
    git(tmp_path, "checkout", "-qb", "side", unrelated)
    detached = commit(tmp_path, "src/b.py")
    git(tmp_path, "checkout", "-q", "--detach", unrelated)
    for invalid in ("0" * 40, "HEAD", "--help", unrelated, weakened, detached):
        assert main(args + ["record-commit", "1", "--", invalid]) == 1
        assert load_state(tmp_path / "state.json").gates[0].status == "PENDING"
    valid = commit(tmp_path, "src/b.py")
    assert main(args + ["record-commit", "1", valid]) == 0
    assert main(args + ["verify-all"]) == 0
    git(tmp_path, "checkout", "-q", "--detach", unrelated)
    assert main(args + ["verify-all"]) == 1
    assert load_state(tmp_path / "state.json").gates[0].status == "FAILED"


def test_reconcile_cannot_keep_stale_success(tmp_path: Path, capsys) -> None:
    args = setup_task(tmp_path)
    path = tmp_path / "state.json"
    state = load_state(path)
    state.gates[0].status = "DONE"
    state.gates[0].commit = "f" * 40
    save_state(state, path)
    assert main(args + ["reconcile"]) == 1
    assert load_state(path).gates[0].status == "FAILED"
    main(args + ["current"])
    assert "ALL_GATES_COMPLETED" not in capsys.readouterr().out
    assert main(args + ["verify-all"]) == 1


def test_reject_contract_drift_and_invalid_plans(tmp_path: Path) -> None:
    args = setup_task(tmp_path)
    doc = tmp_path / "orders.md"
    path = tmp_path / "state.json"
    state = load_state(path)
    assert state.gates[0].acceptance == "Handle empty input"
    assert state.gates[0].protected == "tests"
    digest, state.contract_digest = state.contract_digest, ""
    save_state(state, path)
    assert main(args + ["render-worker-prompt", "1"]) == 1
    state.contract_digest = digest
    state.gates[0].status = "UNKNOWN"
    save_state(state, path)
    assert main(args + ["verify-all"]) == 1
    state.gates[0].status = "PENDING"
    state.gates[0].verification = "true"
    save_state(state, path)
    assert main(args + ["render-worker-prompt", "1"]) == 1
    doc.write_text(doc.read_text().replace("pytest tests", "true"))
    assert main(args + ["render-worker-prompt", "1"]) == 1
    assert main(args + ["init", "orders.md"]) == 1
    for invalid in ("", "### Work Order 1: A\n### Work Order 1: B\n"):
        doc.write_text(invalid)
        assert main(["--repo", str(tmp_path), "init", "orders.md"]) == 1


def test_feedback_and_stall(tmp_path: Path, capsys) -> None:
    args = setup_task(tmp_path)
    failure = ["record-failure", "1", "--expected", "empty list", "--actual", "error", "--attempt"]
    for unsafe in ("token=secret", "x" * 241, ""):
        assert main(args + failure + [unsafe]) == 1
    assert main(args + failure + ["guard empty string"]) == 0
    assert main(args + ["verify-all"]) == 1
    capsys.readouterr()
    assert main(args + ["render-worker-prompt", "1"]) == 0
    prompt = capsys.readouterr().out
    for detail in ("empty list", "error", "guard empty string", "Handle empty input", "tests"):
        assert detail in prompt
    assert main(args + failure + ["guard empty string"]) == 1
    gate = load_state(tmp_path / "state.json").gates[0]
    assert gate.status == "ESCALATED"
    assert main(args + ["render-worker-prompt", "1"]) == 1
    assert main(args + ["verify-all"]) == 1


def test_attempt_limit_and_manual_skip(tmp_path: Path) -> None:
    args = setup_task(tmp_path)
    failure = ["record-failure", "1", "--expected", "pass", "--actual", "fail", "--attempt"]
    for index in range(3):
        assert main(args + failure + [str(index)]) == int(index == 2)
    assert load_state(tmp_path / "state.json").gates[0].status == "ESCALATED"
    assert main(args + ["skip", "1"]) == 1
    assert main(args + ["skip", "1", "--reason", "deferred after review"]) == 0
    assert main(args + ["verify-all"]) == 0


def test_protected_files_survive_separate_edits(tmp_path: Path) -> None:
    args = setup_task(tmp_path)
    (tmp_path / "tests/check.py").write_text("pass")
    assert main(args + ["render-worker-prompt", "1"]) == 1
    commit(tmp_path, "tests/check.py")
    assert main(args + ["record-commit", "1", commit(tmp_path, "src/a.py")]) == 1
    assert main(args + ["verify-all"]) == 1


def test_skip_example_is_not_a_tag() -> None:
    plan = parse_work_orders("### Work Order 1: Enforce result\n- **Accept**: Handle [skip] text")
    assert plan.gates[0].status == "PENDING"


def test_wrapped_contract_fields_survive_resume(tmp_path: Path, capsys) -> None:
    plan = tmp_path / "wrapped.md"
    plan.write_text(
        "### Work Order 1: retries\n"
        "- **Files:** `a.py`,\n  `b.py`\n"
        "- **Accept:** Retry timeouts,\n  never retry permanent failures\n"
        "- **Verify:** `pytest\n  tests/test_retries.py`\n"
        "- **Change:** Update the policy\n"
    )
    args = ["--repo", str(tmp_path), "--state-file", str(tmp_path / "ledger.json")]
    assert main(args + ["init", "wrapped.md"]) == 0
    assert main(args + ["render-worker-prompt", "1"]) == 0
    output = capsys.readouterr().out
    assert "never retry permanent failures" in output
    assert "a.py, b.py" in output
    assert "pytest tests/test_retries.py" in output
    plan.write_text(plan.read_text().replace("never retry", "always retry"))
    assert main(args + ["reconcile"]) == 1


def test_mixed_work_order_headings() -> None:
    plan = parse_work_orders(
        "### WO-02 `[low]` Harden contract\n- **File:** graph/builder.py\n"
        "#### WO-05: Next [DONE]\n- **File:** other.py\n"
        "### Item 8: Final\n"
    )
    assert [g.number for g in plan.gates] == [2, 5, 8]
    assert plan.gates[0].file == "graph/builder.py"
    assert plan.gates[0].tag == "low"
    assert plan.gates[1].status == "PENDING"


def test_reject_changed_instructions(tmp_path: Path) -> None:
    doc = tmp_path / "orders.md"
    plan = "### Work Order 1: fix\n- **Find:** old\n- **Change:** use new\n"
    doc.write_text(plan)
    args = ["--repo", str(tmp_path), "--state-file", str(tmp_path / "ledger.json")]
    assert main(args + ["init", "orders.md"]) == 0
    for word in ("old", "new"):
        doc.write_text(plan.replace(word, "different"))
        assert main(args + ["reconcile"]) == 1
        assert main(args + ["render-worker-prompt", "1"]) == 1
