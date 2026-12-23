# Docs index

## Sibling repositories

Keep `anki`, `fund`, `networking`, and `ryusoh.github.io` under one directory.
The shared Python 3 runner lives in `ryusoh.github.io`. Set `SIBLINGS_ROOT` to
the directory containing the checkouts if they live elsewhere.

From the Anki repo root, run `./siblings` for status, `./siblings diff` to
review changes, or `./siblings grep 'make sync-check'` to search tracked
files for literal text. Use `./siblings check` for sync checks. Preview
full verification with `./siblings --repo anki --repo fund gate --dry-run`.
Remove `--dry-run` to run the selected gates one at a time.

## Anki knowledge graph

- [anki-knowledge-graph-architecture.md](anki-knowledge-graph-architecture.md) — data flow, GitHub/R2 split, schema (start here)
- [security-protocol.md](security-protocol.md) — private-data protection layers, pre-commit security check, incident response
- [anki-data-fetch.md](anki-data-fetch.md) — `make fetch` / `data/anki/fetch` mechanics and SQLite WAL lag
- [r2-sync.md](r2-sync.md) — R2 staging layout, `hash_map.json` incremental sync, and `--sync` orphan deletion
- [graph-analysis-guide.md](graph-analysis-guide.md) — `graph/analyze.py` CLI usage
- [deck-aliases.md](deck-aliases.md) — deck alias table (`J`, `C`, `E`, `S`, `T`, `F`)

## Repo-wide conventions & runbooks

- [creating-an-addon.md](creating-an-addon.md) — anatomy of a self-contained addon + test pattern
- [mathjax-rendering.md](mathjax-rendering.md) — Anki's reviewer vs editor MathJax engines, the disabled `textmacros` extension, and offline render reproduction
- [gotchas.md](gotchas.md) — cross-cutting operational gotchas: worktree concurrency, precommit-fix commit behavior, slow network, make -n guard
- [js-testing.md](js-testing.md) — which JS test suites actually run
- [js-typing-strategy.md](js-typing-strategy.md) — `jsconfig.json`/`checkJs` strict-mode whitelist strategy
- [lint-and-quality.md](lint-and-quality.md) — formatting/lint/type/security gate
- [limited-network.md](limited-network.md) — slow-uplink survival: push retry/chunking, NET_DEADLINE upload caps, `make -n` refusal
- [delegation-specs.md](delegation-specs.md) — how to write a design spec for another agent to implement
- [free-tts-setup.md](free-tts-setup.md) — `awesome_tts` free neural TTS flow and VOICEVOX/Kokoro local setup
- [missing-media.md](missing-media.md) — why a `[sound:]` ref can play nothing; diagnosis, causes, recovery
- [anki-dupe-check.md](anki-dupe-check.md) — duplicate-check pipeline (fields_check, csum, strip semantics) and modern collection schema, verified 25.02.5

## Open design specs

- [field-snapshot-undo.md](field-snapshot-undo.md) — `field_snapshot_undo` addon spec: field revision ring to recover deleted MathJax

## Archived research & completed specs

Point-in-time investigation notes, historical snapshots, and implemented design specs live under `docs/research/` (`project-handover.md`, `git-ignore-audit.md`, `graph-merger-tdd.md`, `terminal-calendar-ranges.md`, `precommit-speed.md`, `auto-itaigi-spec.md`, `free-tts-apis.md`, `free-tts-services-spec.md`, `pagerank-pipeline-audit.md`).
