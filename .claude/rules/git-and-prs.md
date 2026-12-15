---
paths:
  - ".github/**"
  - "docs/**"
  - ".agents/**"
---

# Commits, PRs, Docs & Skills Rules

- **Conventional Commits** (commits and PR titles): `type(scope): summary` with `type` in `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `chore`, `build`, `ci`, `style`; optional lower-case scope; imperative lower-case summary `<= 72` chars, no trailing period, no emoji. Wrap the body at ~72 cols explaining what and why.
- **PR structure:** Publish as one commit with a real diff and no scratch files (amend + `git push --force-with-lease` on revision). Body: **What & why** (1–2 sentences); **Verification** (exact commands + pasted results, e.g. `make precommit SKIP=1`); **Visual?** ("no visual surface" or "visual — human review required (draft)").
- **Bot PR hygiene:** `make bot-pr-check` (`tools/check_bot_pr_hygiene.py`) rejects empty commits, zero-content files, test deletions, stray artifacts, and `eslint-suppressions.json` complexity ratchet regressions.
- **Docs hygiene:** `make docs-check` (`tools/doc_structure.py`) enforces two-tier `docs/` layout, lowercase kebab-case prose names, `docs/README.md` index coverage, and repo-local links. `make lint` runs `markdownlint-cli`, `tools/check_md_boxes.py`, and `tools/check_md_latex.py`.
- **Skills & sync:** Author skills in `.agents/skills/<name>/SKILL.md` (no `---` horizontal rules in skill bodies; single-line `description: Use when ...`). Run `python3 tools/sync_commands.py` to regenerate `.claude/commands/`, `.claude/rules/`, and `.claude/settings.json`; `make sync-check` catches drift.
- **Workflow maintenance:** When bumping action versions in `.github/workflows/*.yml`, verify the tag exists first (`gh api repos/<owner>/<repo>/git/refs/tags/v<N>`).
