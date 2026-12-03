---
name: consolidate-docs
description: Audit and consolidate repo Markdown docs — extract concise living specs under docs/, update docs/README.md, archive point-in-time findings to docs/research/, update cross-references, and verify gates. Use when docs feel scattered, duplicated, or drifted from live code.
argument-hint: "[optional scope, e.g. 'graph' or 'all']"
---

# Consolidate Docs (`/consolidate-docs`)

Keep `docs/` crisp under a two-tier documentation structure:

- **`docs/` (top-level):** Lean living addon specs, pipeline guides, and repo
  runbooks (every top-level `docs/*.md` file must be linked in
  `docs/README.md`).
- **`docs/research/`:** Point-in-time investigation findings, superseded
  designs, and archived work-order history (create `docs/research/` when first
  archiving).

Optional scope from user: `{{args}}`.

## 1. Fast single-pass inventory

Run one in-memory Python scan over `git ls-files` instead of spawning per-file
`git grep` loops (keeps the audit `<1s`):

```bash
python3 -c '
import glob, os, subprocess
paths = sorted(glob.glob("docs/*.md") + glob.glob("docs/research/*.md"))
tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True).stdout.splitlines()
corpus = {}
for t in tracked:
    if t.endswith((".md", ".py", ".js", ".mjs", ".yml", ".yaml", ".json", "Makefile", ".gitignore")) and not t.startswith("data/"):
        try:
            with open(t, errors="ignore") as f:
                corpus[t] = f.read()
        except OSError:
            pass
for p in paths:
    with open(p) as f:
        lines = f.readlines()
    title = next((l.strip() for l in lines if l.startswith("#")), "")
    meta = [l.strip() for l in lines[:18] if any(k in l.lower() for k in ["status", "superseded", "moved", "date:", "working doc", "findings", "executed", "in-progress", "canonical"])]
    bn = os.path.basename(p)
    refs = [t for t, txt in corpus.items() if t != p and bn in txt]
    print(f"{p:56} | {os.path.getsize(p)//1024:3d}KB | {len(refs):2d} refs | {title[:60]}")
    if meta:
        print(f"    META: {meta[0][:100]}")
'
```

If `{{args}}` narrows the scope, focus on the matching cluster; otherwise audit
all top-level `docs/*.md` files.

## 2. Classify into the two-tier architecture

1. **Keep at top-level `docs/`:** Focused living guides, architecture specs,
   and `docs/gotchas.md` / `docs/lint-and-quality.md`.
2. **Extract / refresh a living spec:** When live behavior is split across
   overlapping docs, write or update one concise canonical spec under `docs/`
   (`<topic>.md`). **Always verify live CLI flags, addon functions, Makefile
   targets, and paths directly against source code (`tools/`, addon packages,
   `js/`, `Makefile`, `DESIGN.md`)** rather than copying stale prose.
3. **Archive to `docs/research/`:** Point-in-time investigations, superseded
   designs, and completed work-order docs. Add a 2–3 line blockquote right below
   the `#` title linking to the canonical `../<spec>.md`.
4. **Retire (delete):** Obsolete wrapper docs or superseded rollup summaries
   once their durable facts live in a canonical guide.

Present the classification table and confirm with the user before moving or
deleting files unless they already asked to execute directly.

## 3. Anki doc gates & reference updates

- Use plain `mv` and `rm` (not `git mv` / `git rm`) when leaving changes unstaged
  for user review.
- **Update `docs/README.md` (`tests/test_docs_index.py`):** Every top-level
  `docs/*.md` file (except `README.md`) must have a `- [...](<name>.md)` link
  in `docs/README.md`, and `docs/README.md` must have zero dangling links.
- **Jekyll 3.10 Liquid guard (`tests/test_docs_liquid_guard.py`):** Any
  Pages-visible markdown file (outside dot-directories) must contain zero bare
  double-opening-brace spans — wrap template examples in Liquid raw/endraw tags
  or reword prose.
- Grep repo-wide for every moved or deleted filename (`git grep -n -E '<pat>'`),
  checking `Makefile`, `.github/workflows/`, `AGENTS.md`, `DESIGN.md`,
  `.agents/skills/*/SKILL.md`, `docs/README.md`, `docs/*.md`, and
  `tools/test_doc_tool_references.py`.
- Run `python3 tools/sync_commands.py` after any edit under `.agents/skills/` so
  `.claude/commands/` stays fresh.

## 4. Format and verify gates

- Format **only** created/edited Markdown files (never run repo-wide Prettier
  over excluded/unrelated paths):
  - `python3 tools/check_md_boxes.py --fix <files>`
  - `python3 tools/check_md_latex.py --fix <files>` (keep inline `$...$` math
    outside `**bold**` spans)
  - `./node_modules/.bin/prettier --write <files>`
  - `npx markdownlint-cli --fix <files>` (or `make lint-md-fix`)
- Run targeted checks first:
  - `make sync-check`
  - `make design-check` (if `DESIGN.md` changed)
  - `pytest tools/test_skills.py tools/test_doc_tool_references.py tests/test_docs_index.py tests/test_docs_liquid_guard.py -q`
- Run the CI gate solo: `make precommit SKIP=1` (never run
  `make precommit-fix YOLO=1` when leaving changes unstaged, as it runs
  `git add -A`).
- Check `git status --short` and list every added, modified, and deleted file
  before asking the user for commit acknowledgement.
