---
name: sibling-repo-sync
description: Use when propagating reusable tooling, gates or shared agent improvements from Anki to applicable sibling repos
argument-hint: "[what to sync, e.g. 'the complexity gate' or 'depcheck']"
---

## Select targets

Only the originating coordinator runs this once after verification. For a
manual invocation, use the requested change and targets. Respect local-only
scope and human approval requirements. Never propagate an incoming sync.

1. Use the current diff and known stacks before reading other repos. Skip
   add-on behavior, data, research, generated output, incidental edits and
   repo-specific changes. Stop silently if nothing reusable remains.
2. Match the improvement to a shared workflow or tool. All siblings have JS,
   Python tooling and agent skills. Fund has a Python pipeline and dashboard,
   networking has native tools and an extension, and `ryusoh.github.io` is a
   static site. For each candidate read only its profile at the Anki repo root,
   `.agents/skills/sibling-repo-sync/references/<repo>.md`, using the exact
   filename (`fund.md`, `networking.md` or `ryusoh.github.io.md`).
3. Check that target's current `AGENTS.md`, `Makefile` and relevant files.
   Skip equivalent implementations and incompatible targets. Mark each
   assignment as an incoming sync. Leave sibling changes uncommitted for
   review unless the user explicitly requests shipping.

## Shared safeguards

- For Anki, run `make precommit SKIP=1` from the root. Its Makefile owns
  `VERIFY_GATE` without pre-commit hooks. `lint` includes design checks,
  `complexity-py` limits the non-vendored average to A and `conftest.py`
  mocks `aqt` and `anki`. Prettier formats Markdown. Check new files for Liquid
  delimiters before staging because `tests/test_docs_liquid_guard.py` scans
  tracked Markdown only.
- Regenerate commands locally with each target's generator. Use single-line
  skill frontmatter and avoid horizontal rules in skill bodies.
- Keep lint targets gitignore-aware or explicitly exclude `.agents/state/` so
  caches containing other repos stay outside the gate.
- Adapt changes to this skill only for selected targets in the same pass.

## Process

Delegate one subagent per applicable sibling to research, edit, and run scoped fast
checks in parallel, **but serialize `npm install` / uncached `npx` calls
(shared `~/.npm` cache lock) and the final full-repo CI-parity gate (one repo
at a time) to avoid cache-lock hangs and CPU oversubscription on the shared
host**. When installing npm devDependencies, pass `--prefer-offline --no-audit
--no-fund` with a bounded timeout. Brief each with:

1. **Reference implementation:** concrete files in `~/dev/anki` carrying the
   pattern (config, Makefile target, hook, doc).
2. **Adapt to the target:** measure rules and ceilings against the target's own
   structure and `AGENTS.md` — drop decorative rules that match nothing it
   cares about, enable checks that fit, and adapt repo-local names (e.g. `ship`
   modes: `anki` "Mode B", `networking` "Branch mode", `ryusoh.github.io` a
   linear flow).
3. **Wire into the real CI gate:** read `.github/workflows`, `Makefile`, and
   `.pre-commit-config.yaml` first so the check runs in the actual CI path.
4. **Baselines and ratchets:** for legacy violations, pair error severity with
   a shrink-only baseline (ESLint bulk suppressions model); zero violations
   ships baseline-free.
5. **Probe protocol:** append a violating probe to an unmodified tracked file
   → confirm gate fails → `git restore` → confirm gate passes and `git status`
   is clean (let restore errors surface rather than masking with `|| true`;
   probing an untouched file avoids wiping your real edits on restore).
6. **Self-scanning scanner gates:** a source scanner (like
   `thinking-check`) scans its own comments too. Keep sample banned phrasings
   out of real comments (construct test fixtures dynamically, e.g. `'i' + 't'`)
   and run the scanner over its own source before finishing.
7. **Dependency-cruiser alias proof:** wire aliases via a webpack-config stub
   (avoids TS v7's `missing-typescript-transpiler` warning on
   `options.tsConfig`; `enhancedResolveOptions` rejects alias keys). Prove
   resolution by comparing `"N modules, M dependencies"` with and without
   aliases — identical dependency counts and no inflated external-node count.
   Skip stubs when a repo has no aliases.
8. **Python import-linter:** `grimp` lacks PEP 420 namespace-package support,
   so check `__init__.py` and edge visibility first; if invisible, document
   the skip with measurements and unblock criteria. Invoke via the click entry
   point (`python -m importlinter.cli` silently no-ops) and gitignore/delete
   `.grimp_cache/`.
9. **Finish per repo:** iterate with scoped checks, then run the full
   CI-parity gate once at the end sequentially across repos after parallel
   scoped edits finish (for docs-only changes in `networking`, decide whether the
   10-min container run is warranted first). Format new config files, update affected
   guidance and report violation counts, resolution proof, files changed,
   probe exit codes, gate result, and evidenced skip decisions.

## After the sync & resilience

- Update only affected reference profiles for confirmed drift. Keep
  repo-specific docs inside each sibling repo.
- Because each subagent is isolated to its own repo, if a provider error kills
  parallel workers mid-flight, resume each failed worker to audit `git status`
  / `git log` and continue. Any parallel work touching `~/dev/anki` follows
  AGENTS.md "Shared checkout".
