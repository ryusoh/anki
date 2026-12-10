# JS typing strategy

Why this repo type-checks JS via `jsconfig.json` + `checkJs` instead of
migrating to TypeScript, and how the whitelist grows.

## TL;DR

- **No `.js` → `.ts` migration.** `js/` has **no build step** (see
  `AGENTS.md`'s Layout section); introducing `.ts` would force one.
- **The cheap alternative:** `jsconfig.json` with `"strict": true` and
  `checkJs`, applied to an `include` list that grew incrementally until it
  covered all of `js/`. JSDoc annotations only — no `.ts`, no runtime change.
- Wired into `make typecheck-js`, part of `VERIFY_GATE` in the `Makefile` (so
  `make verify` / `make precommit SKIP=1` / CI all run it) — **blocking**.
  With full coverage this fails if any file under `js/` regresses.

## Status

- `jsconfig.json` checks **all first-party code under `js/`** — `js/types/*.d.ts` plus every `js/**/*.js` — under `"strict": true` and `"checkJs": true`, with only `js/vendor/**` excluded (third-party). The whitelist grew incrementally one module at a time (the recipe is kept below for future additions, e.g. a new module that lands unannotated); it reached full coverage in December 2026.
- `package.json`'s `"imports"` field (`#js/*` → `./js/*`, `#ui/*` →
  `./js/ui/*`) resolves correctly under `moduleResolution: "bundler"` — no
  extra `paths` config needed in `jsconfig.json`.
- Everything else outside the whitelist is unchecked. Expand it
  incrementally: add a file's path to `include` and bring it to zero strict
  errors in the same change, one file at a time.

## Rules

- **Never** use `any`, `@ts-ignore`, `@ts-nocheck`, `@ts-expect-error`, or an
  `eslint-disable` to silence a strict error — type it correctly. (With full
  coverage there is no "outside the whitelist" to hide in.)
- **Never add `@types/node`** — this is browser-facing webview code; Node
  ambient types aren't needed and can drag in unrelated globals.
- `js/vendor/**` is permanently excluded (third-party, not ours to type).
- Shared/global type declarations go in `js/types/*.d.ts` (type-only, `.d.ts`
  files are never served). **Never put `export {}` or `import` in ambient
  declaration files** — any top-level import or export turns a `.d.ts` into an
  ES module, causing `declare module "..."` to be treated as module augmentation
  (which cannot introduce new ambient modules).
- **Web-root-absolute dynamic imports (`/js/...`)**: TypeScript treats a leading `/`
  as an absolute filesystem path. To type web-root imports without pulling untyped
  scripts into compilation, use wildcard pattern declarations (`declare module "*/<file>.js"`)
  in a pure ambient `.d.ts`.

## Annotation recipes (fmt- and coverage-safe)

Patterns that survived bringing 14 modules to zero — prefer them over
near-neighbours that `make fmt` or the c8 branch floor (`package.json`'s
`"c8"` thresholds) will bite:

- **Inline `/** @type */` casts are fmt-fragile.** On long or nested
  expressions Prettier reflows parentheses and can re-attach the cast to a
  different subexpression — the file still parses, but tsc then type-checks
  the inner expression against the asserted type, producing TS2571/TS2352
  errors that appear only _after_ `make fmt`. Hoist the operand to a `const`
  first (`const xT = /** @type {T} */ (/** @type {unknown} */ (x));`) or keep
  the cast on one line, and re-run `npx tsc -p jsconfig.json` after `make
fmt` whenever a file uses inline casts.
- **One `@type` annotation per property.** Two assignments to the same
  `this.x` carrying different JSDoc types silently conflict — TS keeps one
  and reports the other's shape at unrelated sites. Declare the type once (at
  the constructor or first assignment) and leave later assignments bare.
- **Lazy caches (`this.x = this.x || fallback`)**: the first-assignment
  self-read errors TS2565 ("used before being assigned"). Fix with a cast on
  the self-read — `this.x = /** @type {T} */ (this.x) || fallback` — not by
  pre-initializing in the constructor: a ctor `= null`/`= {}` makes the
  fallback arm unreachable and drops the c8 branch floor.
- **Match legacy semantics with casts; don't add `||` fallbacks.** Fields
  that legacy code reads bare (yielding `NaN`/`undefined` when absent)
  should be asserted — `/** @type {number} */ (x)` — not "repaired" with
  `|| 0`: every new `||`/ternary arm counts toward the branch floor and the
  existing suites won't exercise it. Catch blocks are the same story:
  `/** @type {Error} */ (e).message` beats `e instanceof Error ? e.message :
String(e)` (two arms, one usually dark).
- **`/* c8 ignore next N */` counts lines.** Adding JSDoc above or inside an
  ignored block shifts what `N` must span; a wrong `N` silently re-includes
  those arms in the report. Recount after editing anywhere near one.
- **Trust `npx tsc -p jsconfig.json` over IDE squiggles.** Editor tsservers
  analyse buffer snapshots with their own bundled TypeScript; the repo pins
  `"typescript": "^7.0.2"` and the gate is the CLI result.
- **`include` paths that don't exist are silently ignored.** A misspelled or
  moved path in `jsconfig.json` compiles fine and reports zero errors for
  that file — a false "done". After adding a path, `ls` the file (or glob
  it) to confirm it exists, and confirm the error count actually changed.
- **tsc diagnostics go to stdout, not stderr.** When tallying a full-repo
  scan in a script, parse `stdout + stderr` together; parsing only
  `stderr` reports "0 errors" on a tree full of them.
- **No `{function(): T}` closure types in JSDoc here.** TS 7.0.2 rejects
  inline function-type literals in `@typedef`/`@param`/`@returns` (TS1003/
  TS1005). Declare `@callback Name` with an `@returns {T}` and reference
  `Name` instead.
- **`in`-narrowing misfires against lib.dom.** `"requestIdleCallback" in
window` narrows the `else` branch to `never` (lib.dom declares the
  property), so code there becomes untypeable. Use
  `typeof window.requestIdleCallback === "function"` for feature detection
  under `checkJs`.

## Expanding the whitelist (historical recipe — coverage is now full)

The whitelist grew one module at a time until December 2026, when the last
modules reached zero and `include` became `["js/types/*.d.ts", "js/**/*.js"]`.
For a future module that lands unannotated (or when reviving this process in
another repo):

1. Run `npx tsc -p jsconfig.json` — if it's clean, pick the first-party file
   with the fewest strict errors (check the full-repo scan by temporarily
   setting `include` to `["js/types/*.d.ts", "js/**/*.js"]` with `js/vendor`
   excluded, tally errors per file, then delete the temp config before
   committing). The temp config must live in the **repo root**: `extends`
   resolves relative to the config file's own directory, so a config in
   `/tmp` fails to find `./jsconfig.json` and reports "No inputs found".
2. Add that file's path to `include` in `jsconfig.json`.
3. Fix every strict error with JSDoc (`@param`, `@returns`, `@typedef`) —
   never suppress.
4. Confirm `npx tsc -p jsconfig.json` exits 0 and `make typecheck-js` (or the
   full `make verify`) is green.
