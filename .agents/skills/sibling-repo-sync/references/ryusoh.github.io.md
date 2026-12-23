# `~/dev/ryusoh.github.io`

JS-only static site (plain `<script>`, no ES
modules, no Python data pipeline). Default branch: **`master`**. CI runs
`pre-commit run --all-files` plus direct `npx` steps (not `make`), so a
Makefile-wired check also needs a workflow step for CI enforcement. Local
non-staging CI-parity gate: `make gate` (`check` + `test`, ~1 min, includes
`design-check`); `make precommit-fix` runs `.pre-commit-config.yaml` hooks
with `--hook-stage manual` while CI runs the default `pre-commit` stage, so
local hooks need `stages: [pre-commit, manual]` (includes `design-md-lint` for
`DESIGN.md`), uses `|| true`, and stages auto-fixes via `git add -u`.
`lint-js`/`lint-css` use `--max-warnings=0`; prettier runs via
`./scripts/run-npx.sh prettier` (which closes stdin on `exec npx` unless a
stdin flag is passed to avoid `npm@12` PTY stalls). `package-lock.json` is
authoritative (`pnpm-lock.yaml` drifts out-of-band).
Python tooling lives in `tools/sync_commands.py` + `tools/__tests__/` (pytest
via `/Users/lz/dev/.venv`, wired into a pre-push hook
`pytest -q || [ $? -eq 5 ]`, unwired in Makefile). `ci.yml` uses
`fetch-depth: 0` and Python 3.12. `ship` is a single linear `master` flow
(`make check` + `make test`, asks before push). Shares the home repo's
`.github/workflows/pages.yml` shape (GitHub Pages deploy + service-worker
cache stamping + 3-attempt deploy retry with backoff, synced Nov 2026;
branch `master`, cache prefix `ryusoh-cache-`).

Markdownlint excludes `"#.agents/state/**"` via CLI arguments. ESLint and
Prettier also exclude this cache.
