---
name: implement-action-items
description: Execute the work orders in an action-items doc one at a time, verifying and committing after each item without pushing. Use when the user points you at a doc containing tagged work orders (Find/Change/Verify) and asks you to implement them.
argument-hint: "[path/to/action-items.md]"
---

# Implement action items

Execute the work orders in **{{args}}** (or the doc from the conversation) in
order, one at a time. You are the implementer: the authoring agent verified the
anchors and snippets, so apply them literally and report anything that fails to
match rather than redesigning it.

Invoking this skill (including via a `/goal` wrapper, though the skill stays
harness-agnostic) authorizes a local commit per verified work order unless a
higher-priority user rule forbids auto-committing (in that case, leave edits
unstaged and list the modified files). Pushing stays with the user.

Initialize a fresh ledger with `python3 -m tools.task_harness init <doc>`
or resume the existing one. For each later command use
`python3 -m tools.task_harness --state-file <ledger> <command>` with the
path printed at initialization. Keep the original plan and protected checks intact.

## Per work order

1. **Tags.** `[skip]` → record as skipped (routed to a stronger model).
   `[visual]` → implement, and flag "visual — human review required" in the
   report (unit tests cannot observe Anki's WebView render).
2. **Anchor.** Find the exact `Find` string in the named file. If it fails to
   match exactly, record the mismatch and move to the next item — the doc's
   author fixes work orders, not you.
3. **Change.** Make exactly the stated change and nothing else; leave `data/`
   and vendored trees (`review_heatmap/libaddon/`, `_vendor/`, minified
   bundles) untouched.
4. **Verify.** Run the item's Verify commands from the repo root (root
   `conftest.py` mocks `aqt`/`anki`; scoped Python runs go through
   `make test-py SUITE=<addon>/tests`) plus the preamble's format/lint
   commands. Try a counterexample against the original and changed behavior.
   Record failures with `record-failure <gate> --expected <result> --actual <observation> --attempt <approach>`.
   Use short, sanitized summaries. Inspect `render-worker-prompt <gate>`
   before retrying. Stop that order on escalation and request review.
   On failure, apply the item's fallback once if it has one;
   otherwise undo only your edits for that item (confirm with `git diff <file>`
   that every hunk is yours), record the failure, and move on.
5. **Commit that item alone.** Stage by name (`git add <files you changed>`;
   leave `precommit-fix` `YOLO=1`/`MSG=` unused since it runs `git add -A`),
   commit with a Conventional Commits subject (`type(scope): summary`, ≤ 72
   chars) referencing the work-order number in the body. Each item gets its own
   new commit — leave earlier commits and the remote as they are.
   Run `record-commit <gate> <sha>` with the verified commit. When commits are
   unauthorized, leave the order open.

## Final report

Run `verify-all` before claiming completion. List done orders with commit
hashes, skips with reasons and unresolved orders with a safe diagnostic.
Link each outcome to check results and counterexamples. Flag the hardest
change to undo, anything untested and decisions made without user input.

## Resume protocol

After an interruption or compaction: check `git status --short`,
`git log -n 5 --oneline`, and the state ledger
(`reconcile` then `current`) to locate the first work order without a commit. State its
number, target file, and Verify command before calling tools.
