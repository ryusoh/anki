---
paths:
  - "*/__init__.py"
  - "*/tests/**"
  - "graph/**"
  - "data/anki/**"
  - "tools/**"
  - "conftest.py"
  - "pyproject.toml"
  - "mypy.ini"
---

# Python, Add-ons & Pipeline Rules

- **Run from the repo root** with `.venv/bin/python3` (`make install` + `make install-dev`). Root `conftest.py` mocks `aqt`/`anki`; running `pytest` inside an add-on subdir fails to import them. Use `python3` (`python` is absent from PATH).
- **Scoped checks:** `make test-py SUITE=<addon>/tests` (or `make test-addon ADDON=<dir>`) and `make typecheck-addon ADDON=<dir>`. Full suite: `make check-py` (parallel per-suite pytest with a 75% combined coverage floor).
- **Quality gate (`make quality-py`):** Runs `ruff`, `black`, `mypy`, `bandit`, `xenon --max-average A --max-modules F --max-absolute F` (complexity ratchet), and `import-linter` (addon independence). Auto-format with `make fmt-py` (`black`, with `skip-string-normalization = true` — do not run unconfigured `ruff format`).
- **Test layout:** Put tests in the owning module's `test_<module>.py` instead of catch-all `test_missing.py` / `test_*_coverage.py` / `test_*_gaps.py` files. Patch `addon.tooltip` rather than replacing `sys.modules['aqt.utils']` after another test may have imported the add-on (import-order race).
- **New add-ons & field debugging:** Python 3.9 floor, layout, and hooks live in `docs/creating-an-addon.md`. Debug field-transform add-ons against real cards with `python3 tools/dump_field.py --contains '<text>'`.
- **Data & vendored code:** `data/anki/` is pipeline output — regenerate via `make fetch`, never hand-edit generated data. Leave `review_heatmap/libaddon/`, `_vendor/`, and `_vendor_legacy/` untouched.
- **Gotchas & R2:** Enforce SQLite parameterization and flat `tools/` imports (`docs/gotchas.md`). R2 sync & cache pruning: `docs/r2-sync.md`, `make verify-r2`, `make prune-sync-caches`.
- **Mutation testing (manual only):** `make mutate-py` (mutmut on `strip_html_tags`).
