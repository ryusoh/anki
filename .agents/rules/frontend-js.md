---
paths:
  - "js/**"
  - "tests/**"
  - "sw.js"
  - "jsconfig.json"
  - "eslint.config.*"
  - ".dependency-cruiser.cjs"
---

# Frontend JS & TypeScript Rules

- **Type checking (`tsc`):** Always run `make typecheck-js` (or `./node_modules/.bin/tsc -p jsconfig.json`) — never bare `tsc` or `npx tsc`. See `docs/js-typing-strategy.md`.
- **JS testing & coverage:** `make check-node` runs `tools/check_jsdom_pin.mjs`, `tools/node_test_runner.mjs` (c8 coverage), and Jest (`review_heatmap/tests/`). See `docs/js-testing.md`.
- **Dependency structure:** `make depcheck` runs `dependency-cruiser` on `js` and `sw.js` using `.dependency-cruiser.cjs` and `#js/` / `#ui/` aliases (`.dependency-cruiser.webpack.cjs`).
- **ESLint & complexity:** `make lint-js` / `make lint-fix`. The `eslint-suppressions.json` complexity ratchet only shrinks via `npx eslint --prune-suppressions` (`make bot-pr-check`).
- **Formatting:** Run `make fmt` (Prettier) after hand-editing JS, CSS, MD, HTML, or JSON files.
- **Service worker & vendor:** `sw.js` precaches `/`, `/terminal/`, `/graph/` and serves `/data/anki/` and `/graph/*.json` network-first (`js/ui/service_worker_register.js` unregisters on localhost). Leave `js/vendor/`, `assets/vendor/`, and `*.min.js` untouched.
- **Security traps:** Enforce DOM XSS and HTML escaping conventions (`docs/gotchas.md`, `docs/security-protocol.md`).
