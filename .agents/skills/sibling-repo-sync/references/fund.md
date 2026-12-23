# `~/dev/fund`

Static vanilla-JS/CSS financial dashboard + Python data
pipeline. Default branch: `main`. CI gate: `make precommit-fix` (runs format,
lint, JS/Python tests, and `.pre-commit-config.yaml` hooks whose eslint uses
`--max-warnings=0`, plus `make design-check` for `DESIGN.md`; `make verify`
adds mypy, bandit, and sync-check without running hooks, so wire new checks
into `verify` deps and `precommit-fix`).
`precommit-fix` auto-fixes without committing or pushing and finishes with
`make sync-check`. Inspect `git status` before using it in a shared tree.
Diff-coverage gate requires 90% on PR diffs. `data/` is
pipeline output; tracks `.ts` under `js/ui/cal-heatmap-src/`;
`scripts/vendor/` and `tests/js/__mocks__/vendor/` are first-party (vendored
exclusions are `assets/vendor/`, `js/vendor/`, `tests/js/vendor/`). Agent
tooling lives in `scripts/agents/` (`gate_guard.py`, `prior_prs.py`,
`check_commit_message.py`), while skill sync is `scripts/sync_commands.py` at
top level; Python tests live in `tests/python/`. `ci.yml` checks out with
`fetch-depth: 0`. Shares the home repo's `.github/workflows/pages.yml`
shape (GitHub Pages deploy + service-worker cache stamping + 3-attempt
deploy retry with backoff, synced Nov 2026).

Fund alone has a `.husky/pre-push` fast-forward/deletion guard and
`.github/workflows/commit-lint.yml`. Markdownlint CLI2 uses `gitignore: true`
and ignores `.markdownlintignore`. ESLint and Stylelint exclude `.agents/state/**`.
