---
name: branch-cleanup
description: Prune the repo down to main — delete branches of merged/closed PRs, audit remaining branches for content worth merging (salvage via squash or discard), clean up worktrees. Use when the user asks to clean up branches, delete stale/closed-PR branches, or reduce the repo to only the main branch.
---

Reduce the repo to a single `main` branch (local and remote), salvaging
anything worth keeping. Run from the **primary checkout** (first entry in
`git worktree list`; `main` stays checked out there, outside linked worktrees).

## 1. Survey and classify

```bash
git fetch --prune origin
git worktree list
git branch -vv
git branch -r
gh api --paginate 'repos/{owner}/{repo}/pulls?state=all&per_page=100' \
  --jq '.[] | [.number,.state,.closed_at,.merged_at,.head.repo.full_name,.head.ref,.head.sha,.base.ref] | @tsv'
```

Compare local and origin tips separately. Match PRs by source repository
and exact branch name. If the survey fails or ownership is unclear, stop.
Apply the first matching rule:

- **Keep** `main`, protected, held, checked-out or active branches and
  any branch used as the head or base of an open PR, including drafts.
- **PR merged** into `main` at the exact tip — delete as in step 2.
- **PR closed without merging** — use the procedure below only when the
  most recently closed PR matches the tip exactly.
- **Other PR history** — preserve changed or reused branches for review.
- **No PR** — delete ancestors of `origin/main` as in step 2 and audit
  other branches in step 3.

### Archive and clear closed PR branches

Only during user-requested branch cleanup, inspect the closed PR and its
diff. Preserve uncertain work. Confirm the PR is still closed and unmerged,
its head belongs to origin and the full head SHA matches every existing
tip of this branch. Skip divergent tips. Recheck the keep rules and PR
state immediately before each deletion.

Set `BRANCH`, `PR` and `HEAD_SHA` from the verified PR. Archive the commit
locally before clearing either branch. Stop on any failure or mismatch.

```bash
set -eu
ref="refs/heads/$BRANCH"
archive="refs/anki/archive/closed-pr/$PR/$HEAD_SHA"
git update-ref "$archive" "$HEAD_SHA" ""
# Only if the remote branch exists
git push --force-with-lease="$ref:$HEAD_SHA" origin ":$ref"
# Only if the local branch exists and remains idle and unchecked out
printf 'verify %s %s\ndelete %s %s\n' "$archive" "$HEAD_SHA" "$ref" "$HEAD_SHA" |
  git update-ref --stdin
```

On retry, reuse an existing archive only after verifying its exact SHA.
Report the PR number, archive ref and expanded recovery command
`git branch -- "$BRANCH" "$archive"`. Keep the archive. Discarding unique
work without recovery still requires confirmation under step 3.

## 2. Delete safe buckets

```bash
git branch -d <branch>
git push origin --delete <branch>                               # if remote exists
```

Respect hook failures. Bypassing a hook requires explicit user approval.
For squash-merged local
branches where `-d` refuses, confirm `git diff origin/main...<branch> --stat`
is empty or superseded on `main`, then use `git branch -D <branch>`.

## 3. Audit unmerged buckets

Inspect `git log --oneline origin/main..<ref>` and
`git diff origin/main...<ref> --stat` (for remote-only refs, diff
`origin/<branch>`), then choose one outcome:

- **Already on `main`** (empty or superseded net diff) — delete as in step 2
  with evidence.
- **Worth merging** — salvage one branch at a time via `/ship` Mode B
  (squash-merge into `main`, `make precommit SKIP=1` green, push, then delete).
- **Discard** (unrecoverable content) — get explicit user confirmation listing
  what will be lost before `git branch -D` / `git push origin --delete`. When
  unsure between salvage and discard, show the diff stat and last commit date
  and let the user decide.

## 4. Clean up worktrees and report

Remove worktrees whose branch was deleted (`git worktree remove <path>`; warn
instead of forcing if uncommitted changes exist). End with `git branch -a`
showing `main` and all retained branches, and report a table
of branch, bucket, action (deleted/merged/kept), and one-line evidence.

## Invariants

- Kept: `main`, branches with an open PR, and branches checked out in another
  active worktree (`git worktree list`).
- `main` ends green: every salvage merge passes `make precommit SKIP=1` before
  pushing.
- AGENTS.md "Shared checkout" rules apply throughout.
