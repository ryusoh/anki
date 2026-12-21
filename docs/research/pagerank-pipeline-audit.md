# PageRank Pipeline Audit & Action Items

Point-in-time audit of the PageRank pipeline (`graph/builder.py`,
`graph/references.py`, `graph/export_data.py`, `graph/export_history.py`,
`graph/pagerank_report.py`, and `Makefile`) against the exported graph
(167,750 nodes, 2,248,849 links) on 2026-12-21.

## Implementer preamble

- Execute one work order at a time in order.
- Every `Find` string below is a unique anchor verified against the repo at
  audit time; line numbers may drift. Report mismatches instead of
  improvising.
- Format/lint commands: `make fmt-py` (Python, `black` with
  `skip-string-normalization = true`), `make quality-py`, `make fmt`
  (Prettier for Markdown), `make lint`, and `make docs-check`.
- Never hand-edit generated files under `data/` or vendored trees
  (`review_heatmap/libaddon/`, `_vendor/`, minified bundles).
- Commit locally only when authorized by the user; list modified files
  before requesting commit confirmation, and leave pushing to the user.

## Work orders

### WO-01 `[low]` Tighten PageRank convergence and warn on fallback (Finding 5)

- **File:** `graph/builder.py`
- **Find:**

  ```python
  def _compute_pagerank(G, alpha=0.85, max_iter=100, tol=1e-06):
  ```

- **Change:** Set defaults `max_iter=500, tol=1e-12` (with docstring updated)
  and log a warning via `logging.getLogger(__name__).warning(...)` in the
  `except nx.PowerIterationFailedConvergence:` branch instead of falling
  back silently.
- **Guardrail:** Keep the uniform-distribution fallback return value so
  `test_compute_pagerank_no_convergence` in
  `graph/tests/test_builder_top_nodes.py` continues to pass.
- **Verify:** `make test-py SUITE=graph/tests/test_builder.py` and
  `make test-py SUITE=graph/tests/test_builder_top_nodes.py`

### WO-02 `[skip]` Add per-deck PageRank helper (Finding 16)

- **File:** `graph/builder.py`
- Add `compute_per_deck_pagerank(G, alpha=0.85, max_iter=500, tol=1e-12)` so
  each deck's PageRank sums to `1.0` independently (matching
  `graph/analyze.py`). Routed to a stronger model because it adds a new
  public helper and unit tests.

### WO-03 `[low]` Pass `deck_name` in `find_references_incremental` (Finding 3a)

- **File:** `graph/references.py`
- **Find:**

  ```python
      all_fields = _prepare_note_fields(all_deck_notes)
  ```

- **Change:** Pass `deck_name`:

  ```python
      all_fields = _prepare_note_fields(all_deck_notes, deck_name)
  ```

- **Guardrail:** Without `deck_name`, the CJK sub-phrase filter is silently
  skipped during incremental updates.
- **Verify:** `make test-py SUITE=graph/tests/test_references.py`

### WO-04 `[trivial]` Raise `MIN_FRONT_LENGTH` from 1 to 2 (Finding 7)

- **File:** `graph/references.py`
- **Find:**

  ```python
  # Minimum front field length to consider for matching
  MIN_FRONT_LENGTH = 1
  ```

- **Change:** Set `MIN_FRONT_LENGTH = 2`.
- **Guardrail:** Fix `test_short_fronts_ignored` in
  `graph/tests/test_references.py` (it asserted `e['source'] == 'a'`
  instead of `e['target'] == 'a'`).
- **Verify:** `make test-py SUITE=graph/tests/test_references.py`

### WO-05 `[skip]` Word-boundary checks for Latin matches (Finding 6)

- **File:** `graph/references.py`
- Add `_has_valid_boundaries(text, start, end, pattern)` and apply it to
  `_compute_df`, `_scan_chunk`, `_find_refs_aho`, `_find_refs_bruteforce`,
  and `_scan_target` so ASCII substrings (`gator` in `navigator`, `hind`
  in `behind`, `fish` in `selfish`) stop creating false links while CJK
  substring matching keeps working. Requires new tests.

### WO-06 `[skip]` Suppress word-to-example-sentence feedback loops (Finding 8)

- **File:** `graph/references.py`
- Drop reciprocal `front_in_back` edges `A -> B` when `B -> A` is a
  `front_in_front` edge and `B`'s front is strictly longer than `A`'s
  front, breaking the cycle where a word card dumps its PageRank into an
  example sentence shown on its back. Requires design verification and new
  tests.

### WO-07 `[low]` Split on Japanese punctuation and filter grammar fragments (Finding 9)

- **File:** `graph/references.py`
- **Find:**

  ```python
  # Delimiters for splitting front fields into sub-phrases
  _SPLIT_RE = re.compile(r'[()（）\[\]【】:：\-—–/|,，;；""\"\'?？]')
  ```

- **Change:** Add `。！？!、・` to `_SPLIT_RE`, and skip common polite/auxiliary
  Japanese sentence-ending fragments (e.g., `します`, `ました`, `ません`,
  `でした`, `です`, `ます`, `ている`, `ていた`) that slip under the 2% DF cap.
- **Guardrail:** Keep `_CJK_RE` filtering intact so real 2-char CJK words
  like `名刺` remain eligible.
- **Verify:** `make test-py SUITE=graph/tests/test_references.py`

### WO-08 `[skip]` Recompute PageRank on incremental export, fix precision, and invalidate cache on sample-size change (Findings 1, 2, 3b, 4a, 16)

- **File:** `graph/export_data.py`
- Rebuild PageRank via `compute_per_deck_pagerank` after incremental and
  full builds; store `sample_arg` in cache and force a full rebuild when
  `sample_arg` changes or a large corpus shift occurs; refresh full deck
  edges when the 2% DF threshold moves for a changed deck; and round
  PageRank to 10 decimals (`round(pr, 10)`) instead of 6. Requires new
  tests in `graph/tests/test_export_data.py`.

### WO-09 `[low]` Filter manual reschedules, apply day rollover, and sort output in `export_history.py` (Findings 4b, 10, 11)

- **File:** `graph/export_history.py`
- **Find:**

  ```python
  def _process_reviews(review_files, cid_to_nid, nid_to_guid):
  ```

- **Change:** Add `rollover_hour=4` parameter (with `--rollover-hour` CLI
  flag); skip entries where `rev.get('type') == 4 or rev.get('ease') == 0`;
  subtract `timedelta(hours=rollover_hour)` before formatting `%Y-%m-%d`;
  and replace `list(history[d])` with `sorted(history[d])` for
  deterministic output.
- **Guardrail:** Keep `--public` behavior unchanged.
- **Verify:** `make test-py SUITE=graph/tests/test_export_history.py`

### WO-10 `[low]` Fix deck headings, dedup, wording, precision, tie-breaking, and escaping in `pagerank_report.py` (Findings 4c, 12, 13, 14, 15, 16)

- **File:** `graph/pagerank_report.py`
- **Find:**

  ```python
      for deck in sorted(by_deck.keys()):
          deck_cards = by_deck[deck]
          connected = [c for c in deck_cards if c['links_total'] > 0]
          isolated = [c for c in deck_cards if c['links_total'] == 0]

          lines.append(f'## {deck} ({len(deck_cards)} cards)\n')
  ```

- **Change:**
  - Format deck names with `.replace('\x1f', '::')`.
  - Use `notes` / `notes reviewed` / `total notes in graph` wording.
  - Note per-deck PageRank in the report header.
  - Sort connected deterministically by
    `(-c['pagerank'], -c['links_in'], c['front'], c['id'])` and isolated by
    `(c['front'], c['id'])`.
  - Format PageRank with `:.8f`.
  - Skip concept deduplication for truncated 60-char labels and report the
    number of collapsed duplicate concepts in the section heading.
  - Collapse newlines and escape Markdown metacharacters in table cells and
    isolated list items.
- **Guardrail:** Leave `strip_html`'s 60-char limit in `export_data.py`
  alone (`test_strip_html_edge_cases` asserts length 60).
- **Verify:** `make test-py SUITE=graph/tests/test_pagerank_report.py`

### WO-11 `[trivial]` Run `pagerank_report.py` in `make graph-local` (Finding 17)

- **File:** `Makefile`
- **Find:**

  <!-- markdownlint-disable MD010 -->

  ```makefile
  graph-local:
  	@echo "📊 Exporting local private graph data..."
  	@python3 graph/export_data.py all
  	@python3 graph/export_history.py
  ```

  <!-- markdownlint-enable MD010 -->

- **Change:** Append `@python3 graph/pagerank_report.py` after
  `export_history.py`.
- **Guardrail:** Do not add it to `graph-public` (reports contain private
  card fronts).
- **Verify:** `grep -A4 '^graph-local:' Makefile`

### WO-12 `[skip]` Add unit tests for `export_history.py` and `pagerank_report.py` (Finding 18)

- **Files:** `graph/tests/test_export_history.py`,
  `graph/tests/test_pagerank_report.py`
- Add direct unit tests covering reschedule filtering, rollover boundary,
  deterministic sorting, deck name formatting, truncation-safe dedup,
  Markdown escaping, precision formatting, and note wording.

### WO-13 `[low]` Increase PageRank rounding precision in secondary exporters (Finding 4d)

- **Files:** `graph/quick_3d.py`, `graph/incremental_export.py`
- **Find** (both files):

  ```python
                  'pagerank': round(pagerank, 6),
  ```

  and

  ```python
                  'pagerank': round(data.get('pagerank', 0), 6),
  ```

- **Change:** Use `round(..., 10)` in both files so all exporters share
  consistent precision.
- **Verify:** `make test-py SUITE=graph/tests/test_quick_3d.py` and
  `make test-py SUITE=graph/tests/test_incremental.py`
