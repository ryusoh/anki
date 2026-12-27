"""Task harness state ledger: externalize execution state to avoid attention drift.

Provides a deterministic state machine for multi-step agent workflows.
Work orders are parsed from an action-items/findings markdown document and
tracked in a disk-backed JSON state file.

Usage::

    python3 -m tools.task_harness init docs/research/task.md
    python3 -m tools.task_harness current
    python3 -m tools.task_harness reconcile
    python3 -m tools.task_harness render-worker-prompt 1
    python3 -m tools.task_harness record-failure 1 --expected x --actual y --attempt z
    python3 -m tools.task_harness record-commit 1 <commit_sha>
    python3 -m tools.task_harness status
    python3 -m tools.task_harness verify-all
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if __package__ and not TYPE_CHECKING:
    from . import task_evidence as evidence
else:
    import task_evidence as evidence


@dataclass
class GateItem:
    id: str
    number: int
    title: str
    tag: str
    file: str
    status: str  # PENDING, IN_PROGRESS, DONE, SKIPPED, FAILED, ESCALATED
    commit: str | None = None
    verification: str | None = None
    notes: str | None = None
    acceptance: str = ""
    protected: str = ""
    failures: list[dict[str, str]] = field(default_factory=list)


@dataclass
class TaskState:
    task_id: str
    source_doc: str
    total_gates: int
    current_gate_index: int
    gates: list[GateItem]
    mounts: dict[str, list[str]] | None = None
    contract_digest: str = ""


def extract_mounts(gates: list[GateItem]) -> dict[str, list[str]]:
    """Group unique gate target files by top-level category."""
    mount_map: dict[str, set[str]] = {}
    for gate in gates:
        if not gate.file:
            continue
        # Support comma-separated files
        for raw_path in gate.file.split(","):
            p = raw_path.strip()
            if not p:
                continue
            parts = Path(p).parts
            category = parts[0] if parts else "root"
            mount_map.setdefault(category, set()).add(p)
    return {k: sorted(v) for k, v in sorted(mount_map.items())}


def parse_work_orders(markdown_content: str, source_doc: str = "") -> TaskState:
    """Parse work orders from markdown content."""
    pattern = re.compile(
        r"^#{2,5}[ \t]+(?:Work Order[ \t]+|Item[ \t]+|WO-)(\d+)\b[ \t:—-]*([^\n]*)$",
        re.MULTILINE | re.IGNORECASE,
    )
    matches = list(pattern.finditer(markdown_content))
    gates: list[GateItem] = []
    for index, match in enumerate(matches):
        num = int(match.group(1))
        title = match.group(2).strip()
        if num < 1 or not title:
            raise ValueError("Expected a positive work order number and a title")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(markdown_content)
        body = markdown_content[match.end() : end].strip()

        tag = evidence.order_tag(title, body)

        target_file, acceptance, verify_cmd = evidence.contract_fields(body)
        initial_status = "SKIPPED" if tag == "skip" else "PENDING"

        gates.append(
            GateItem(
                id=f"gate-{num}",
                number=num,
                title=title,
                tag=tag,
                file=target_file,
                status=initial_status,
                verification=verify_cmd or None,
                acceptance=acceptance,
                protected=evidence.protected_paths(body),
            )
        )

    task_name = Path(source_doc).stem if source_doc else "task-workflow"
    mounts = extract_mounts(gates)
    return TaskState(
        task_id=task_name,
        source_doc=source_doc,
        total_gates=len(gates),
        current_gate_index=0,
        gates=gates,
        mounts=mounts,
    )


def get_default_state_path(repo_root: Path, task_id: str = "state") -> Path:
    """Return default path for state file under .agents/state/."""
    state_dir = repo_root / ".agents" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / f"{task_id}.json"


def save_state(state: TaskState, state_file: Path) -> None:
    """Save task state to JSON file."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "task_id": state.task_id,
        "contract_digest": state.contract_digest,
        "source_doc": state.source_doc,
        "total_gates": state.total_gates,
        "current_gate_index": state.current_gate_index,
        "mounts": state.mounts or {},
        "gates": [asdict(g) for g in state.gates],
    }
    state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_state(state_file: Path) -> TaskState:
    """Load task state from JSON file."""
    if not state_file.is_file():
        raise FileNotFoundError(f"State file not found: {state_file}")
    data = json.loads(state_file.read_text(encoding="utf-8"))
    gates = [GateItem(**g) for g in data.get("gates", [])]
    return TaskState(
        task_id=data.get("task_id", "task"),
        contract_digest=data.get("contract_digest", ""),
        source_doc=data.get("source_doc", ""),
        total_gates=data.get("total_gates", len(gates)),
        current_gate_index=data.get("current_gate_index", 0),
        gates=gates,
        mounts=data.get("mounts", {}),
    )


def validate_commit(repo_root: Path, commit_sha: str) -> bool:
    """Check that the revision identifies a reachable commit."""
    return evidence.verified_commit(repo_root, commit_sha) is not None


def derive_scoped_tools(target_file: str) -> list[str]:
    """Derive minimal required toolset based on target file type (Jupiter OCS routing)."""
    p = target_file.lower().strip()
    if p.endswith(".py"):
        return ["ruff (lint)", "mypy (types)", "pytest (test)", "view_file", "replace_file_content"]
    if p.endswith((".js", ".mjs", ".jsx")):
        return ["eslint (lint)", "tsc (types)", "jest (test)", "view_file", "replace_file_content"]
    if p.endswith(".css"):
        return ["stylelint (lint)", "screenshot (visual)", "view_file", "replace_file_content"]
    if p.endswith(".md"):
        return ["markdownlint", "prettier", "thinking-check", "view_file", "replace_file_content"]
    return ["view_file", "replace_file_content", "scoped verify command"]


def _gate(state: TaskState, query: str) -> GateItem:
    key = query.strip().lower()
    for gate in state.gates:
        if key in (str(gate.number), gate.id.lower()):
            return gate
    raise ValueError(f"Gate '{query}' not found in task '{state.task_id}'.")


def render_worker_prompt(state: TaskState, gate_query: str) -> str:
    """Render the approved work order and bounded repair context."""
    target = _gate(state, str(gate_query))
    if target.status in ("ESCALATED", "SKIPPED", "DONE"):
        raise ValueError(f"Gate {target.number} is {target.status}. Stop for coordinator review.")

    target_file_str = target.file if target.file else "(see work order)"
    verify_str = target.verification if target.verification else "make verify"
    scoped_tools = derive_scoped_tools(target_file_str)
    tools_str = ", ".join(f"`{t}`" for t in scoped_tools)

    return f"""# Work Order Execution Task: Gate {target.number}

You are an ephemeral, stateless worker agent executing a single discrete work order.
Do not assume any conversational history from previous steps. All state is externalized.

## Work Order Specification
- **Task ID**: {state.task_id}
- **Source Document**: {state.source_doc}
- **Gate ID**: {target.id} (Gate {target.number})
- **Title**: {target.title}
- **Target File**: `{target_file_str}`
- **Tag**: `[{target.tag}]`
- **Acceptance**: {target.acceptance or target.title}
- **Protected checks**: {target.protected or "Preserve the acceptance tests"}
- **Verify Command**: `{verify_str}`
- **Scoped Toolset (OCS Routing)**: {tools_str}

{evidence.feedback(target)}

## Execution Instructions
1. **Locate & Read**: Inspect the target file `{target_file_str}`.
2. **Atomic Modification**: Make only the minimal changes required for this work order. Never perform drive-by edits.
3. **Verify**: Run `{verify_str}` unchanged. Try a counterexample and show the result before and after the fix. Never weaken the acceptance checks.
4. **Report**: List the evidence, hardest change to undo, untested behavior and decisions made without user input.
"""


def reconcile_state(state: TaskState, repo_root: Path) -> tuple[bool, GateItem | None, str]:
    """Recheck pinned commits and keep every unresolved gate visible."""
    plan = (repo_root / state.source_doc).read_text(encoding="utf-8")
    evidence.validate_plan(state, parse_work_orders(plan), repo_root, plan)
    for g in state.gates:
        if g.status == "DONE":
            commit = evidence.verified_commit(repo_root, g.commit, g.file, g.protected)
            if not commit:
                g.status = "FAILED"
                g.notes = "Recorded commit is missing, unreachable or violates the work order."
            else:
                g.commit = commit

    pending_gates = [g for g in state.gates if g.status not in {"DONE", "SKIPPED"}]
    pc = pending_gates[0] if pending_gates else None
    converged = pc is None

    done_count = sum(1 for g in state.gates if g.status == "DONE")
    skipped_count = sum(1 for g in state.gates if g.status == "SKIPPED")
    pending_count = len(pending_gates)

    lines = [
        f"Reconciled task '{state.task_id}': {done_count}/{state.total_gates} DONE, {skipped_count} SKIPPED, {pending_count} PENDING."
    ]
    if pc:
        lines.append(f"Program Counter -> Gate {pc.number} ({pc.id}): {pc.title}")
        lines.append(
            f"  Target File: {pc.file or '(unspecified)'} | Verify: {pc.verification or 'make verify'}"
        )
    else:
        lines.append("Status: Fully converged to declared intent (100% complete).")

    return converged, pc, "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Task harness state ledger for autonomous agent gate management."
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Path to repository root")
    parser.add_argument("--state-file", type=Path, default=None, help="Custom path to state file")

    sub = parser.add_subparsers(dest="command", required=True)

    # init <doc>
    init_parser = sub.add_parser("init", help="Initialize state from markdown document.")
    init_parser.add_argument("doc", type=Path, help="Path to markdown document")

    # status
    sub.add_parser("status", help="Print overall task status.")

    # current
    sub.add_parser("current", help="Print current active gate as JSON.")

    # reconcile
    sub.add_parser(
        "reconcile", help="Reconcile state ledger against git ground truth and advance PC."
    )

    # render-worker-prompt <gate>
    prompt_parser = sub.add_parser(
        "render-worker-prompt",
        help="Render a stateless, zero-tacit-context prompt for a specific gate.",
    )
    prompt_parser.add_argument("gate", help="Gate number or ID (e.g. 1 or gate-1)")

    # record-commit <gate_num> <commit_sha>
    record_parser = sub.add_parser("record-commit", help="Record commit for gate.")
    record_parser.add_argument("gate", help="Gate number or ID (e.g. 1 or gate-1)")
    record_parser.add_argument("commit", help="Commit SHA hash")

    evidence.add_failure_parser(sub)

    # skip <gate_num>
    skip_parser = sub.add_parser("skip", help="Mark a gate as skipped.")
    skip_parser.add_argument("gate", help="Gate number or ID")
    skip_parser.add_argument("--reason", default="", help="Reason for skipping")

    # verify-all
    sub.add_parser("verify-all", help="Verify all gates are done or skipped.")

    return parser


def _initialise(args: argparse.Namespace) -> int:
    repo = args.repo
    doc_path = repo / args.doc
    source = doc_path.relative_to(repo) if doc_path.is_relative_to(repo) else doc_path
    plan = doc_path.read_text(encoding="utf-8")
    state = parse_work_orders(plan, str(source))
    evidence.validate_plan(state, state, repo, plan)
    state_file = args.state_file or get_default_state_path(repo, state.task_id)
    if state_file.exists():
        raise ValueError("Existing task. Resume or choose a fresh --state-file.")
    save_state(state, state_file)
    print(f"Initialized {state.total_gates} gates from {doc_path.name} -> {state_file}")
    return 0


def _update(args: argparse.Namespace, state: TaskState, state_file: Path) -> int:
    target = _gate(state, args.gate)
    if args.command == "record-commit":
        if target.status in {"SKIPPED", "DONE"}:
            raise ValueError("Gate is already closed")
        sha = evidence.verified_commit(args.repo, args.commit, target.file, target.protected)
        if not sha:
            raise ValueError(
                "Expected a reachable commit touching the scope and preserving protected checks"
            )
        target.status, target.commit = "DONE", sha
    elif args.command == "record-failure":
        evidence.record_failure(target, args)
    elif args.command == "skip":
        if not args.reason.strip() or target.status == "DONE":
            raise ValueError("Skip needs an open gate and a reason")
        target.status, target.notes, target.commit = "SKIPPED", args.reason.strip(), None
    save_state(state, state_file)
    print(f"Gate {target.number} {target.status} {target.commit or ''}".rstrip())
    return int(target.status == "ESCALATED")


def _execute(args: argparse.Namespace) -> int:
    repo = args.repo

    if args.command == "init":
        return _initialise(args)

    state_file = args.state_file or get_default_state_path(repo, "task-workflow")
    # If default doesn't exist, pick the newest json file in .agents/state/
    if not state_file.is_file() and not args.state_file:
        state_dir = repo / ".agents" / "state"
        if state_dir.is_dir():
            files = sorted(state_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            if files:
                state_file = files[0]

    if not state_file.is_file():
        print("Error: No active state file found. Run 'init' first.", file=sys.stderr)
        return 1

    state = load_state(state_file)
    converged, pc, summary = reconcile_state(state, repo)
    if args.command in {"reconcile", "verify-all"}:
        save_state(state, state_file)
        print(summary)
        if args.command == "verify-all":
            return int(not converged)
        return int(any(g.status in {"FAILED", "ESCALATED"} for g in state.gates))

    if args.command == "status":
        done = sum(1 for g in state.gates if g.status == "DONE")
        skipped = sum(1 for g in state.gates if g.status == "SKIPPED")
        pending = state.total_gates - done - skipped
        print(f"Task: {state.task_id} ({state.source_doc})")
        print(f"Progress: {done}/{state.total_gates} done, {skipped} skipped, {pending} pending")
        for g in state.gates:
            commit_str = f" [{g.commit[:8]}]" if g.commit else ""
            print(f"  [{g.status:10}] Gate {g.number}: {g.title} ({g.tag}){commit_str}")
        return 0

    if args.command == "current":
        print(json.dumps(asdict(pc) if pc else {"status": "ALL_GATES_COMPLETED"}, indent=2))
        return 0

    if args.command == "render-worker-prompt":
        print(render_worker_prompt(state, args.gate))
        return 0

    return _update(args, state, state_file)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _execute(args)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
