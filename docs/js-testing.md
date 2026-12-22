# JS testing: where tests run (and where they silently don't)

The Python side of this repo auto-discovers every `<addon>/tests/` suite. **The JS
side does not.** Exactly two locations are executed by `make check-node`:

1. **Root `tests/`** — `tools/node_test_runner.mjs` recursively scans _only_ the
   repo-root `tests/` directory for `*.test.js` / `*.test.cjs` / `*.test.mjs` and
   runs each file as a plain `node` process (`--experimental-vm-modules` for ESM).
2. **`review_heatmap/tests/`** — run separately via jest.

A `*.test.js` anywhere else is **silently never executed** — it shows up in
`git ls-files`, looks like coverage, and gates nothing. (This bit us:
`graph/tests/*.test.js` sat dead for months, importing modules that no longer
existed, and nothing failed.)

**Why `review_heatmap/tests/` isn't in the coverage numbers**: `make
check-node` runs it as a separate, uninstrumented `npx jest` invocation after
the root suite's `c8`/`node_test_runner.mjs` pass finishes — it's a pass/fail
gate only. The two suites use different runners (plain `node:test` vs. jest+
jsdom) with different coverage engines (`c8`/V8 vs. jest's own Istanbul), and
nothing merges the two reports. This is deliberate scope, not an oversight —
see the jsdom section below for why `review_heatmap/tests/` can't just move
onto the root runner.

**Worktree footgun (fixed 2026-07-11)**: `package.json`'s
`testPathIgnorePatterns` used to list a bare `/.claude/`, meant to stop jest
from crawling into nested Claude Code worktree copies of the repo (e.g.
`<repo>/.claude/worktrees/*`) when run from the main checkout. But an
unanchored `/.claude/` matches the _whole absolute path_ — so when the
checkout you're running tests from is itself inside `.claude/worktrees/...`
(true for every Claude Code coding session), it matched every single file and
jest silently reported "No tests found" for `review_heatmap/tests/` instead
of failing loudly. Now anchored as `<rootDir>/.claude/` /
`<rootDir>/.venv/`, which still excludes nested worktrees from the main
checkout but no longer nukes the whole suite when the checkout itself lives
under `.claude/`.

## Writing a root `tests/` JS test

- Use `node:test` + `node:assert` — **not** `@jest/globals`. The runner is plain
  node; jest-style named imports crash with
  `SyntaxError: Named export 'beforeEach' not found`.
- Run one file scoped (fast loop), from the repo root:

  ```sh
  node --experimental-vm-modules --no-warnings tests/<name>.test.mjs
  ```

  Full suite with coverage: `make check-node`.

- Testing `js/commands/{due,reviews,retention}.js`? Reuse
  `tests/helpers/chartDomMock.cjs` (`createChartDomMock()` for the
  `#runningAmountCanvas`/`#runningAmountSection`/`#chartLegend`/
  `#runningAmountEmpty` element mocks, `createMockChartClass()` for a
  `window.Chart` stub that records the last render config via
  `getLastConfig()`) instead of re-deriving this boilerplate — see
  `tests/due_calendar.test.cjs` / `tests/retention_calendar.test.cjs` for
  usage. Handler-level tests that also exercise scroll/zoom/dataset
  attributes use a different, broader element mock (see
  `tests/handler_calendar.test.cjs`) — that's a deliberate second idiom, not
  a gap to unify.

## jsdom version constraint (requires Node >= 24.9)

As of PR #594 (`jsdom` `27.4.0` + `parse5` `8.1.1`), the repo uses Node `>= 24.9`
(CI runs Node `24.24.0`, local default is Node `26.3.0`). Node 24.9+ enables
Jest's native synchronous `require(esm)`, which removes the old blocker that
previously pinned `jsdom` to `27.0.0` (and blocked `parse5@8`,
`html-encoding-sniffer@6` / `@exodus/bytes`, and `@csstools/css-calc@3`).

`check-node` runs `tools/check_jsdom_pin.mjs` (tested by
`tests/test_check_jsdom_pin.py`) to verify the active Node runtime is
`>= 24.9.0` before executing Jest — Node `22.18.0` still fails at import time
on `@exodus/bytes/encoding-lite.js`. The script lives in a file (not an inline
backslash-continued `node -e ' \ ...'` recipe in `Makefile`) to avoid the
macOS make 3.81 vs. CI make 4.x syntax trap pinned by
`tests/test_makefile_no_inline_multiline_scripts.py`.

**Historical note (2026-07-11 pin):** On Node `< 24.9`, three independent
transitive dependencies of `jsdom` went ESM-only (`html-encoding-sniffer` →
`@exodus/bytes` at `jsdom@27.4.0+`, `parse5@8` at `jsdom@27.0.1+`, and
`cssstyle` → `@asamuzakjp/css-color@4.1.2+` → `@csstools/css-calc@3`). The
`@asamuzakjp/css-color` override in `package.json` can be dropped in a
follow-up cleanup once verified against a clean `npm ci`.

**Known behavioral gaps vs. jsdom 28+** (still apply at 27.x):

- **`Blob.prototype.arrayBuffer()`** — missing in jsdom 27. Tests that need it
  should call `polyfillBlobArrayBuffer(window)` from
  `tests/helpers/jsdomPolyfills.cjs` right after creating the JSDOM instance.
- **CSSOM zero serialization** — `style.borderRadius = "0"` stays as `"0"` in
  jsdom 27 (vs. `"0px"` in 28+). Both are valid CSS; assertions should expect
  `"0"`.

## Testing browser-side scripts

Scripts like `js/graph/graph.js` execute at module top level against CDN
importmaps (`three`, GSAP) and a live DOM — they cannot be `import`ed under node.
The repo convention is a **source-level regression test**: read the file with
`fs.readFileSync`, then assert on the source (a pattern must / must not appear, a
function body must not reference an out-of-scope variable, …). Pair every
"pattern must NOT appear" assertion with a positive guard asserting what must
_stay_, so the test also catches over-deletion.

Examples: `tests/quantum_shader_scope.test.mjs` (extracts a function body and
pins a scoping bug), `tests/graph_magnetic_thumb_disabled.test.mjs` (pins the
removal of the timeline-thumb magnetic effect while guarding the slider sync).

## Testing Gotchas & Best Practices

### 1. `requestAnimationFrame` and Timer Leaks (Hanging Tests)

Node.js waits for the event loop to empty before exiting. Animation loops (e.g. GSAP, Canvas/WebGL rendering loops, `Sketch`, or custom `requestAnimationFrame` loops) that schedule themselves recursively keep Node's event loop active and cause the test runner process to hang.

- **Always track and clean up timers:** Intercept `globalThis.setTimeout`, `globalThis.requestAnimationFrame`, and `globalThis.cancelAnimationFrame` to record timer IDs (for example in an `activeRafTimers` array) and explicitly clear them in `afterEach` via `clearTimeout`.
- **Polyfill behavior:** Libraries (like `sketch.js`) may fall back to local polyfills that invoke bare `setTimeout` calls (which resolve to Node's native `globalThis.setTimeout`), so intercepting `globalThis.setTimeout` is the safest way to ensure a clean test exit:

```javascript
let activeRafTimers = [];

beforeEach(() => {
  activeRafTimers = [];
  globalThis.requestAnimationFrame = (cb) => {
    const id = setTimeout(() => cb(100), 0);
    activeRafTimers.push(id);
    return id;
  };
  globalThis.cancelAnimationFrame = (id) => {
    clearTimeout(id);
    const idx = activeRafTimers.indexOf(id);
    if (idx !== -1) activeRafTimers.splice(idx, 1);
  };
});

afterEach(() => {
  activeRafTimers.forEach(clearTimeout);
  activeRafTimers = [];
  // restore original functions...
});
```

### 2. Global Navigator Mocking

Node.js has a read-only `globalThis.navigator` property. Attempting to assign `globalThis.navigator = ...` will throw a `TypeError`.

- **Use `Object.defineProperty`:** Mock features by defining configurable properties directly on the existing `globalThis.navigator` object (e.g. `Object.defineProperty(globalThis.navigator, "serviceWorker", { ... })`). Ensure you delete or restore the properties in `afterEach` to avoid test cross-contamination.

### 3. Dynamic Imports and Async Stubs

If your test uses a setup function (like `withCurrentScript`) to stub attributes (like `document.currentScript`) before importing a module via `await import(...)`, the setup wrapper must also be asynchronous.

- **Always await the callback:** If the wrapper cleanup runs synchronously before the dynamic import evaluates, the stubbed properties will be deleted prematurely, leading to incorrect defaults being loaded.

### 4. V8 Coverage vs. Dynamic Import Query Parameters

When testing ES modules in Node, tests sometimes bypass ESM import caching by appending a unique timestamp query parameter:

```javascript
await import(`../js/ambient/config.js?t=${Date.now()}`);
```

While this loads fresh module state, **`c8` (V8 coverage) ignores coverage mapping for URLs with query parameters** because the URL with `?t=...` fails to resolve directly to the local filesystem path.

- **Effect:** First-party source files loaded this way appear with **0% coverage** (or are omitted) in the coverage report.
- **Workaround:** If coverage tracking is required for a module, import it once statically or dynamically without a query parameter.

### 5. Investigating branch-coverage misses

`make check-node` writes raw V8 coverage to a `mktemp -d` directory and
deletes it once the report prints, and the repo-root `coverage/` directory
holds stale artifacts from old runs — pointing `npx c8 report` at either comes
up empty. To keep raw coverage for per-branch inspection (e.g.
`--reporter=json` and its `branchMap`):

```sh
COVDIR=$(mktemp -d) && NODE_V8_COVERAGE=$COVDIR node tools/node_test_runner.mjs
npx c8 report --temp-directory=$COVDIR --reporter=text
```

`node tools/node_test_runner.mjs` alone already prints the per-file table —
the runner drives c8's `Report` class directly (see the comment above
`generateCoverageReport` in `tools/node_test_runner.mjs`); the extra
`c8 report` step is only for machine-readable detail. Exit 1 from the runner
by itself just means the `package.json` `"c8"` floor failed.

Two traps when comparing runs:

- **Totals vary run to run** (~1–5%: 1575 vs 1661 total branches observed on
  an unchanged tree) because V8 coverage only records _executed_ functions —
  timing-sensitive suites (rAF loops, `matchMedia` mocks) occasionally skip
  paths. Compare per-file and per-branch, never aggregate percentages across
  runs.
- **A typing pass regresses coverage through newly-dark branch arms** in files
  the suites load (`||` fallbacks, `instanceof` ternaries, constructor
  pre-inits that dead-arm a lazy `||` — see "Annotation recipes" in
  `docs/js-typing-strategy.md`). The reliable diff is
  `git worktree add /tmp/<name> HEAD`, run the touching test file in both
  trees under `NODE_V8_COVERAGE`, and compare `branchMap` entries by source
  snippet — line numbers shift between versions.

## Candidate ratchet (not yet implemented)

A gate test in root `tests/` asserting that every git-tracked `*.test.{js,cjs,mjs}`
lives under a directory some runner actually executes — the JS analogue of
`tests/test_makefile_test_gate.py`.
