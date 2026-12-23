# `~/dev/networking`

Multi-language net-tools monorepo (JS Chrome
extension, Python, C, eBPF); no `.pre-commit-config.yaml`. Default branch:
`main`. CI gate: `make precommit` (on macOS: `make precommit-docker`, because
raw-socket tests fail on host; host `make test-py`/`lint`/`thinking-check`
need `PY=/Users/lz/dev/.venv/bin/python3` when system `python3` lacks
`pytest`/`xenon`). `precommit-docker` exits 0 amid noisy logs — judge by exit
code; cold path (colima + image build + tests) takes 10+ min, so warm Docker
early and run once at the end. After a container run, clear leftover Linux
ELF binaries in `nas_tools` / `nas_proxy` (`make -C nas_tools clean &&
make -C nas_proxy clean`) if host `make precommit` hits `Exec format error`.
`test-py` hardcodes its pytest dirs (`tools` is already included; new
top-level dirs need registration). `AGENTS.md` #6 restricts unrequested
dep/config edits (#5 pins jest v29); covers `adblock/`. No stylelint or
markdownlint (`prettier --check` covers CSS and Markdown). `ci.yml` rejects
empty PRs and uses `fetch-depth: 0`. `ship` uses "Branch mode" and asks
before push. Generated outputs: `coverage/`, `adblock/dist/`,
`nas_proxy/out/`, `.claude/commands/`, command logs. No Pages deploy
workflow — deploy-retry syncs do not apply.

Prettier excludes `.agents/state/` via `.prettierignore`.
