---
name: consolidate-docs
description: Audit and consolidate repo Markdown docs — keep every living docs/*.md guide linked from docs/README.md, archive point-in-time findings to docs/research/, move docs with deterministic reference rewriting, enforce naming and portable links, and verify gates. Use when docs feel scattered, duplicated, or drifted from live code.
argument-hint: "[optional scope, e.g. 'graph' or 'all']"
---

# Consolidate Docs (`/consolidate-docs`)

Keep `docs/` crisp under a two-tier documentation structure:

- **`docs/` (top-level):** Lean living addon specs, pipeline guides, and repo
  runbooks. Every top-level `docs/*.md` file must be linked from
  `docs/README.md`.
- **`docs/research/`:** Point-in-time investigation findings, superseded
  designs, and archived work-order history (create `docs/research/` when first
  archiving).

Optional scope from user: `{{args}}`.

## 1. Audit the current structure

Run the deterministic gate before editing:

```bash
make docs-check
```

It validates the two-tier layout, lowercase kebab-case prose filenames,
`docs/README.md` coverage, repo-local Markdown links in living documentation,
and portable citations (machine-specific `file://` links are rejected outside
code examples). Historical `docs/research/` prose remains readable but is not
treated as a live link contract.

For content inventory, run one in-memory Python scan over `git ls-files`
instead of spawning per-file `git grep` loops:

```bash
python3 -c '
import glob, os, subprocess
paths = sorted(glob.glob("docs/**/*.md", recursive=True))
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
the complete docs tree.

## 2. Classify by lifetime and audience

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

## 3. Move with deterministic reference rewriting

Do not hand-edit references one file at a time. Preview each move, review the
reported files, then apply it:

```bash
python3 tools/doc_structure.py move OLD_PATH NEW_PATH
python3 tools/doc_structure.py move OLD_PATH NEW_PATH --apply
```

Use repository-relative paths under `docs/` or `docs/research/`. The utility
moves without staging, rewrites tracked literal paths and relative Markdown
links, preserves external HTTP URLs and fragments, and refuses missing sources,
collisions, invalid names, and unsupported directories. Update
`docs/README.md` whenever a living document is added, moved, renamed, or
retired. For deletions, use plain `rm`, preserve durable facts, then run
`make docs-check` and inspect every reported stale reference.

Keep these existing Anki gates green:

- **`docs/README.md` coverage:** every top-level `docs/*.md` file except
  `README.md` must have a `- [...](<name>.md)` link.
- **Jekyll 3.10 Liquid guard (`tests/test_docs_liquid_guard.py`):** Pages-visible
  markdown must contain zero bare double-opening-brace spans; wrap template
  examples in Liquid raw/endraw tags or reword prose.

Run `python3 tools/sync_commands.py` after any edit under `.agents/skills/` so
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
  - `make docs-check`
  - `make sync-check`
  - `make design-check` (if `DESIGN.md` changed)
  - `pytest tools/test_doc_structure.py tools/test_skills.py tools/test_doc_tool_references.py tests/test_docs_index.py tests/test_docs_liquid_guard.py -q`
- Run the CI gate solo: `make precommit SKIP=1` (never run
  `make precommit-fix YOLO=1` when leaving changes unstaged, as it runs
  `git add -A`).
- Check `git status --short` and list every added, modified, and deleted file
  before asking the user for commit acknowledgement.
