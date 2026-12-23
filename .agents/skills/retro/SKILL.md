---
name: retro
description: Retrospective — turn this session's friction into durable repo improvements (the compounding loop)
argument-hint: "[optional focus area, e.g. 'wiktionary parsing' or 'test setup']"
---

You just finished a task in this Anki addons monorepo. Run a **compounding-loop
retrospective** so the next task here is closer to one-shot. Be honest and
concrete, and prefer patching the repo over re-explaining things in chat.

## When to run

An explicit `/retro` runs the full workflow below, even without a focus area.
For automatic runs, the coordinator reviews only the task just completed,
once, before final handoff. Workers pass evidence to the coordinator.

- For minor friction, check the relevant guidance or tool first. If it
  already covers the issue, stop silently.
- For user corrections, repeated failures, avoidable investigation or missing
  knowledge, apply the steps below to that issue. For recurring bugs, prioritize
  a regression test in the affected add-on or root test suite.
- Evaluate the evidence in step 7 before editing. With inconclusive evidence,
  leave the repo unchanged and omit the empty report. Keep unrelated fixes
  out of the task diff and flag actionable follow-ups separately.
- Respect read-only tasks and approval boundaries. Report any changes and
  checks with the task result. A retro never triggers another retro.

## Full workflow

1. **Diagnose the friction.** Look back over THIS session and name the specific
   things that cost tokens or caused back-and-forth: wrong guesses, missing
   context, repeated verification, commands you had to discover, knowledge you
   re-derived from scratch, edits that matched the wrong site, tests run from
   the wrong directory. Quote concrete moments rather than generalizing.
   If `{{args}}` is non-empty, focus the retrospective there.

2. **Map each friction point to a lens, principle, and durable artifact.** Apply
   _fast scoped verification_, _knowledge capture_, _edit precision_,
   _cache-stable context_, and _the compounding loop_. First separate the
   failure lens so you fix the right layer:
   - **`INV` (procedure / mechanics):** tool errors, retries, verification,
     scripts, hooks, or output paths → fix in `Makefile`, `tools/`, or a lint/CI
     gate.
   - **`DOM` (practitioner knowledge):** addon contracts, Qt WebView quirks,
     note-field invariants, or required consistency checks → fix in `docs/` or
     the relevant domain skill (`new-addon`, `batch-card-edit`, `debug-mathjax`,
     `debug-wiktionary`, etc.).
     For each friction point, name the artifact that would have prevented it:
   - a knowledge doc under `docs/` (linked from `docs/README.md`);
   - a test under `<addon>/tests/` or root `tests/`;
   - a `Makefile` target;
   - a lint/CI gate under `.github/workflows/`;
   - `AGENTS.md` — only if the rule is broadly useful and stable, since it is
     auto-loaded in every session.

3. **Check what already exists first.** Read the relevant `AGENTS.md` section,
   `Makefile`, `conftest.py`, `docs/`, `.github/workflows/`, and addon `tests/`
   before adding anything, so you patch real gaps instead of duplicating. Repo
   knowledge belongs in a version-controlled file rather than chat or memory.

4. **Implement the safe, high-leverage fixes now.** Knowledge capture, tests
   pinning corner cases, scoped `Makefile` targets, deduplication, and lint/CI
   gates are usually safe to land immediately. Promote standards up the
   ratchet: prose in `docs/` → a test → a lint/type rule → a CI-blocking
   check — a gate makes the prose redundant, so shrink the prose when you add
   one.

5. **Ask before anything heavy or hard to reverse** — new dependencies, tool
   installs, CI workflow changes, file moves, or outward-facing actions (Anki
   addon publishing, R2 uploads, graph pushes). Present the trade-off and let
   the user choose.

6. **Verify and report.** Run the relevant `make` checks (at minimum
   `make check-py` for Python changes, `make check` for cross-cutting ones,
   `make fmt` for Markdown), keep tests and lint green, and summarize what you
   changed and how it pays off next time. Leave commits to the user unless
   explicitly asked.

7. **Distill the session into a skill delta (ACE step).** Separate _what each
   edit did_ from _what generalizes_:
   - Tag each harness/workflow edit tried this session with a causal verdict:
     `helped`, `hurt`, `no observed effect`, or `confounded`. Prefer
     `confounded` whenever multiple edits changed together or a single run is
     all that stands behind the difference — never invent attribution.
   - Emit at most **one** transferable lesson, and only if non-`confounded`
     evidence supports it (otherwise write `NO_ENTRY`):
     - `cue`: the reusable shape of situation that triggers it (not this task's
       facts)
     - `lesson`: the checkable operation, naming the component it updates
     - `evidence`: the observed edit/execution contrast
     - `confidence`: `high` | `medium` | `low`
   - Keep one-off deck, card, or PR facts out of durable skills and rules — they
     are wrong anchors for future tasks.
   - Edit the existing `.agents/skills/*/SKILL.md` or `AGENTS.md` it belongs to
     rather than spawning a near-duplicate skill. Every line in an auto-loaded
     file is paid for in every session (checked by `tools/validate_harness.py` in
     `make sync-check`), so a line earns its place only if it is a
     repo/environment fact a capable model cannot infer, a user preference, or
     cheaper than rediscovery. Write it as the fact or goal ("`data/anki/` is
     pipeline output — regenerate via `make fetch`"), rather than a new
     prohibition or an incident story (dates and PR numbers belong in commit
     messages and docs). When the section you touch already covers the point,
     merge or replace instead of appending. Run `python3 tools/sync_commands.py`
     and `make sync-check` after any skill edit.

Guiding test: _a correction given today should be impossible to need next month_
— because it now lives in the repo (a doc, a test, a Makefile target, a gate),
not in this conversation.
