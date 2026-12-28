---
name: ship
description: Ship work — verify, commit, push to main; merges branches/worktrees and cleans them up
argument-hint: "[branch_name]"
---

You are tasked with shipping: **{{args}}**

## Pick the mode first

Inspect where you are before touching anything:

```bash
git branch --show-current
git worktree list        # first entry is the primary checkout
git status --short
```

- **Branch-name argument** → Mode B for that branch. If the argument is empty
  or clearly not a branch name (e.g. injected `<system-reminder>` text or a
  sentence), treat it as no argument.
- **No argument, on `main` in the primary checkout** → Mode A: ship the
  working tree as-is.
- **No argument, on a non-main branch or inside a linked worktree** (common for
  spawned background-task sessions) → Mode B for the current branch, plus
  worktree cleanup.

## Mode A — ship the working tree on main

1. **Verify:** `make precommit SKIP=1`. If it fails only on formatting/lint,
   run `make fmt && make fmt-py && make lint-fix` and re-verify.
2. **Commit:** stage the files that make up this change by name (including
   fix-up changes from step 1) and commit with a real conventional-commit
   message describing the change. If `git status` shows dirty files you cannot
   attribute to this work, ask before including them (the checkout is shared).
3. **Push:** `git pull --rebase origin main && git push origin main`.

## Mode B — ship a branch (and its worktree, if any)

1. **Sync:** `git fetch origin`. Work in the branch's own worktree if it has
   one (see `git worktree list`); otherwise `git checkout <branch>`. If the
   branch has an upstream, `git pull origin <branch>`.
2. **Commit pending work on the branch:** uncommitted changes in a worktree are
   part of the deliverable — commit them with a descriptive message before
   merging.
3. **Fix quality and CI failures on the branch:**
   - `make quality-py`; if it fails on formatting, `make fmt-py`.
   - `make check` for tests, then `make precommit SKIP=1` until clean.
   - Commit any fixes.
4. **Merge into main from the primary checkout** (first path in
   `git worktree list`, since `main` stays outside linked worktrees). **Prefer
   a squash merge** — one clean commit on `main`:
   - `git checkout main && git pull origin main`
   - `git merge --squash <branch>`
   - `git commit` with a single conventional-commit message describing the
     whole change (e.g. reuse the branch's main commit subject).
   - On conflicts: `git status`, resolve each file, `git add`, `git commit`.
5. **Final verification on merged main:** `make precommit SKIP=1`.
6. **Push:** `git push origin main`.
7. **Cleanup:**
   - Remove the worktree if the branch lived in one (from the primary
     checkout): `git worktree remove <path>` (`--force` only once nothing
     unshipped remains).
   - `git branch -d <branch>` — after a squash merge Git sees no ancestry, so
     use `git branch -D <branch>` once the squash commit is pushed and nothing
     unshipped remains.
   - Delete the remote branch only if it exists:
     `git ls-remote --exit-code origin <branch> && git push origin --delete <branch>`.
     If a pre-push hook flags the delete as history rewriting, retry it alone
     with `git push --no-verify origin --delete <branch>`.

## Shipping via a GitHub PR

When the change ships as a PR (branch off `main` per AGENTS.md):

1. Push the branch and open the PR with explicit head/base:
   `gh pr create --head <branch> --base main --title ... --body ...` —
   gh can resolve the wrong head in shared checkouts, so pass both flags.
   Title is a Conventional Commit subject ≤ 72 chars (squash merges use it
   verbatim); the body carries what & why, verification commands with
   pasted results, and "no visual surface" or "visual — human review required (draft)".
   Check automatic PR artifacts against the head SHA after checks and review.
   Use `docs/lint-and-quality.md` for optional supplemental evidence.
2. Wait for green with `gh pr checks <N> --repo ryusoh/anki --watch`
   (exits non-zero on failure; background it for long suites). Never parse
   the checks table yourself — check names contain spaces (e.g.
   "Analyze (actions)") and break naive field-splitting loops, which can
   spin forever while everything is already green.
3. Merge: `gh pr merge <N> --squash --delete-branch`.
4. Sync the checkout: `git checkout main && git pull --ff-only`, then delete
   the local branch (`git branch -d`; use `-D` if an older git refuses
   after a squash merge).

## Report

Summarize what shipped: mode used, commits created, gate results, conflicts
resolved, and what was cleaned up.
