# PageRank Pipeline Audit & Delegation Spec

|              |                                                                                                                                                                                                                         |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Status**   | Phase 1 (WO-01, WO-03, WO-04, WO-07, WO-09, WO-10, WO-11, WO-13 + first-pass WO-02/05/06/08/12): **shipped in `c22909a0`**. Phase 2 (redesigned WO-02, WO-05, WO-06, WO-08, WO-12 below): **designed, ready to build**. |
| **Date**     | 2026-12-21                                                                                                                                                                                                              |
| **Baseline** | `HEAD = c22909a0` (verified against live corpus: 167,750 notes, 6 decks)                                                                                                                                                |
| **Scope**    | `graph/builder.py`, `graph/references.py`, `graph/export_data.py`, `requirements.txt`, `graph/tests/test_{builder,references,export_data,export_history,pagerank_report}.py`                                            |
| **Audience** | The implementing agent (`/implement-action-items`). Every design choice is settled below; follow literally and report any anchor mismatch rather than improvising.                                                      |

The key words MUST, MUST NOT, SHOULD, and MAY are to be interpreted as in RFC 2119.

## 1. Implementer preamble

- Execute Phase 2 work orders (WO-02, WO-05, WO-06, WO-08, WO-12) in order, one at a time.
- Every `Find` anchor below was verified verbatim against `c22909a0`. Line numbers are hints only — re-verify by symbol or literal before editing.
- Format and verify commands:
  - Python format: `make fmt-py` (`black` with `skip-string-normalization = true`; never run unconfigured `ruff format`)
  - Python tests: `make test-py SUITE=graph/tests`
  - Python quality gate: `make quality-py` (`ruff`, `black`, `mypy`, `bandit`, `xenon`, `import-linter`)
  - Docs & Markdown: `make fmt`, `make docs-check`, `npx markdownlint docs/research/pagerank-pipeline-audit.md`
- **Hard diff-scope boundary:**
  - Source edits MUST stay within `graph/builder.py`, `graph/references.py`, `graph/export_data.py`, and `requirements.txt`.
  - Test edits MUST stay within `graph/tests/test_builder.py`, `graph/tests/test_references.py`, `graph/tests/test_export_data.py`, `graph/tests/test_export_history.py`, and `graph/tests/test_pagerank_report.py`.
  - `js/graph/graph.js`, `graph/parser.py`, `graph/analyze.py`, `graph/export_history.py`, `graph/pagerank_report.py`, `data/`, and vendored trees (`review_heatmap/libaddon/`, `_vendor/`, minified bundles) MUST have zero diff.
- Commit locally only when authorized by the user; list modified files before asking, and leave pushing to the user.

## 2. Phase 1 ledger (already shipped in `c22909a0`)

| WO    | Finding(s) | Status in `c22909a0`  | Notes                                                        |
| ----- | ---------- | --------------------- | ------------------------------------------------------------ |
| WO-01 | 5          | Done                  | `_compute_pagerank` defaults `max_iter=500, tol=1e-12` + log |
| WO-02 | 16         | Superseded by Phase 2 | Needs `deck=None` guard + contract docs                      |
| WO-03 | 3a         | Done                  | `find_references_incremental` passes `deck_name`             |
| WO-04 | 7          | Done                  | `MIN_FRONT_LENGTH = 2`; `test_short_fronts_ignored` fixed    |
| WO-05 | 6, 9       | Superseded by Phase 2 | Real-deck audit exposed O(N\*E) bottleneck + subphrase noise |
| WO-06 | 8          | Superseded by Phase 2 | Taiwanese deck proved `subphrase_in_back` leak remained      |
| WO-07 | 9          | Folded into WO-05     | Over-broad `_SPLIT_RE` (`、` / `，` / `-` / `'`) refined     |
| WO-08 | 1–4a, 16   | Superseded by Phase 2 | Stale v4 cache, `not HAS_AHO` dupes, DF-floor mismatch       |
| WO-09 | 4b, 10, 11 | Done                  | Reschedule filter, 04:00 rollover, sorted output             |
| WO-10 | 4c, 12–16  | Done                  | `::` headings, 8-dp format, safe dedup, Markdown escaping    |
| WO-11 | 17         | Done                  | `make graph-local` invokes `graph/pagerank_report.py`        |
| WO-12 | 18         | Superseded by Phase 2 | Expand branch coverage + fix `MockAutomaton` test fixture    |
| WO-13 | 4d         | Done                  | `round(..., 10)` in `quick_3d.py` and `incremental_export`   |

## 3. Real-deck evidence driving the Phase 2 designs

Every Phase 2 change was benchmarked against the real 167,750-note collection (`data/cloudflare/collection/notes.json.gz`) with `pyahocorasick` installed:

| Deck         | Notes  | Stored edges (`HEAD~1`) | `c22909a0` edges | Phase 2 design edges | Single-thread scan | Top-3 hubs after Phase 2 design               |
| ------------ | ------ | ----------------------- | ---------------- | -------------------- | ------------------ | --------------------------------------------- |
| `言語::日語` | 51,345 | 610,597                 | 639,006          | 422,996              | 15.5 s             | `行き`, `新幹線`, `好き`                      |
| `言語::粤語` | 34,367 | 197,789                 | 83,036           | 49,280               | 9.3 s              | `可以`, `我哋`, `唔係`                        |
| `言語::英語` | 30,685 | 935,610                 | 648,871          | 152,537              | 3.8 s              | `excerpt`, `(ski) edge`, `(of liquid) course` |
| `言語::呉語` | 18,615 | 93,876                  | 41,893           | 31,058               | 1.3 s              | `阿拉`, `上海`, `样子`                        |
| `金融`       | 17,514 | 340,524                 | 364,388          | 131,584              | 3.1 s              | `underlying asset`, `option`, `leverage`      |
| `言語::台語` | 15,224 | 70,453                  | 36,340           | 26,060               | 2.6 s              | `啥物`, `他的`, `囡仔`                        |

Five concrete defects in `c22909a0` were uncovered by this measurement:

1. **O(N\*E) scan inside `_scan_target` (`graph/references.py:614`):** `matched_in_front = {ek[1] for ek in seen_edges if ek[0] == tgt_guid}` rescans the entire accumulated `seen_edges` set on every note (~3B iterations on Japanese). Replacing it with a per-target dict drops single-threaded Japanese scanning to 15.5 s and simultaneously fixes `subphrase_in_front` shadowing `front_in_front` when Aho-Corasick emits a shorter match first.
2. **Sub-phrase hijacking and delimiter over-splitting (`graph/references.py:53`):**
   - Splitting on `、` / `，` / `—` let full sentences register headwords (`あなた`, `可以`, `ひとつ`) and vocabulary-list cards in 呉語 absorb 20 words' links.
   - Splitting on `-` shredded compounds (`house-to-house`, `bond-yield-plus-risk-premium method`).
   - Splitting on `'` shredded possessives (`animal's pinna`, `men's room`, `an asset's sensitivity`).
   - English parenthetical disambiguators (`hooch (house)`, `hind (fish)`) hijacked common words (`house`, `fish`).
   - `あります` / `ありません` / `ありました` slipped past `_CJK_STOP_SUBPHRASES` (608 spurious links to one sentence).
3. **Incomplete feedback-loop filter (`graph/references.py:123`):** On `言語::台語`, `這馬 -> 這馬幾點？` survived `c22909a0`'s filter because the back-edge was `subphrase_in_back`, leaving `這馬幾點？` (`in=2`) at rank #4. Extending the filter to `('front_in_back', 'subphrase_in_back')` against reverse `('front_in_front', 'subphrase_in_front')` eliminated it.
4. **Incremental export correctness (`graph/export_data.py` + `graph/references.py`):**
   - `CACHE_VERSION` stayed `4` with `cached_sample is not None`, so existing v4 caches silently skip full rebuild even though matching rules and PageRank normalization changed.
   - When `HAS_AHO` is `False`, `find_references_incremental` falls back to `find_references_for_deck_only` and returns ALL edges in the deck, which `export_data.py` appends onto `kept_links`, duplicating unchanged-pair edges.
   - `export_data.py` checked `int(old * _MAX_DF_RATIO) != int(new * _MAX_DF_RATIO)` instead of `max(10, int(n * _MAX_DF_RATIO))`, causing false full-deck rebuilds on small decks (`N < 550`).
5. **`compute_per_deck_pagerank` `None`-deck bug (`graph/builder.py:150`):** `data.get('deck', 'Unknown')` returns `None` when a node explicitly has `deck=None` (which `build_graph` sets via `note.get('deck')`).

## 4. DO-NOT list (with reasons)

- **DO NOT** change `build_graph(..., with_pagerank=True)` to compute per-deck PageRank by default: `graph/tests/test_builder.py::test_pagerank_sums_to_one` and callers of single-deck graphs expect `_compute_pagerank(G)` directly; multi-deck normalization belongs in `compute_per_deck_pagerank`.
- **DO NOT** change `strip_html`'s 60-character truncation in `graph/export_data.py`: `graph/tests/test_export_data.py::test_strip_html_edge_cases` explicitly asserts `len(strip_html(long_str)) == 60`.
- **DO NOT** change `_scan_target`'s positional parameter count: `graph/tests/test_references.py::test_scan_target` passes 6 positional arguments `(tgt, automaton, guid_by_pattern, 'Deck', edges, seen_edges)`. Keep `seen_edges=None` optional.
- **DO NOT** drop ASCII `:` or `/` from `_SPLIT_RE`: `graph/tests/test_references.py::test_tokenize_front` asserts `"hello:world:hello"` splits to `{"hello", "world"}` and `"hi/there"` splits to `{"hi", "there"}`.
- **DO NOT** strip parentheticals in non-English decks: in `金融`, bilingual cards like `群 (group)` and `拉普拉斯近似（laplace approximation）` rely on parenthetical translations for cross-linking.
- **DO NOT** add `pagerank_report.py` to `make graph-public` or let `--public` overwrite `.export_cache.json`: public exports strip card fronts and use a distinct output file.

## 5. Phase 2 work orders (designed replacements for all `[skip]` items)

### WO-02 `[low]` Harden `compute_per_deck_pagerank` for `deck=None` and verify contract (Finding 16)

- **File:** `graph/builder.py`
- **Find** (anchor near line 148):

  ```python
      decks = {}
      for node_id, data in G.nodes(data=True):
          deck = data.get('deck', 'Unknown')
          decks.setdefault(deck, []).append(node_id)
  ```

- **Change:** Treat `None` and empty string decks identically to missing `deck`:

  ```python
      decks = {}
      for node_id, data in G.nodes(data=True):
          deck = data.get('deck') or 'Unknown'
          decks.setdefault(deck, []).append(node_id)
  ```

- **Behavior matrix:**

  | Graph input                                 | Expected `compute_per_deck_pagerank(G)` result                   |
  | ------------------------------------------- | ---------------------------------------------------------------- |
  | Empty `nx.DiGraph()`                        | `{}`                                                             |
  | 2 decks `A` (2 nodes) and `B` (3 nodes)     | `sum(A) == 1.0 ± 1e-9` and `sum(B) == 1.0 ± 1e-9`                |
  | Node with `deck=None` + node without `deck` | Both grouped under `'Unknown'`; `sum == 1.0 ± 1e-9`              |
  | Cross-deck edge `a1 -> b1` (defensive case) | Ignored by `G.subgraph(node_ids)`; each deck still sums to `1.0` |
  | Custom `alpha=0.5` passed through           | Forwarded to `_compute_pagerank` for every deck subgraph         |

- **Tests to add in `graph/tests/test_builder.py`:**
  - `test_compute_per_deck_pagerank_groups_none_and_missing_deck`: verify `G.add_node('u1', deck=None)` and `G.add_node('u2')` share the `'Unknown'` bucket and sum to `1.0`.
  - `test_compute_per_deck_pagerank_ignores_cross_deck_edges`: add edge between deck `'A'` and deck `'B'` and verify each deck still sums to `1.0`.
- **Verify:** `make test-py SUITE=graph/tests/test_builder.py`

### WO-05 `[medium]` Redesign word boundaries, sub-phrase extraction, ownership, and O(out-degree) scanning (Findings 6, 9)

- **File:** `graph/references.py`
- **Design rules (RFC 2119):**
  1. **Delimiters & caps:** `_SPLIT_RE` MUST NOT split on ASCII hyphen `-`, apostrophe `'`, comma `,`/`，`, or Japanese enumeration comma `、` / middot `・`. It MUST split on `[()（）\[\]【】:：—–/|;；""\"?？。！？!]`.
  2. **Max sub-phrases per note:** Define `_MAX_SUBPHRASES_PER_NOTE = 3`. If splitting yields more than 3 surviving candidate sub-phrases, `_tokenize_front` MUST return `set()` (prevents vocabulary-list cards from turning into super-hubs).
  3. **English parenthetical stripping:** Define `_PAREN_RE = re.compile(r'\([^)]*\)|（[^）]*）')`. When `is_english=True` (`'英語' in deck_name`), `_tokenize_front` MUST strip parentheticals before splitting so `(house)`, `(fish)`, `(event)` disambiguators never become sub-phrases.
  4. **CJK grammar stops:** Extend `_CJK_STOP_SUBPHRASES` with `'あります'`, `'ありません'`, `'ありました'`, `'います'`, `'いません'`, `'いました'`.
  5. **Full-front ownership:** Inside `_prepare_note_fields`, compute `full_fronts = {nf['front'] for nf in result if nf['front_len'] >= MIN_FRONT_LENGTH}` and remove any candidate sub-phrase `t in full_fronts` from `nf['subphrases_raw']`. A longer sentence or variant MUST NOT claim a pattern that is another card's full front.
  6. **Unicode word-boundary check:** Replace `_is_ascii_alnum` with `_is_word_char(ch)`: fast-path `if ch.isascii(): return ch.isalnum()`, else `return ch.isalnum() and not _CJK_RE.match(ch)`. Keep `_is_ascii_alnum` only if nothing external imports it — verified via repo grep that nothing outside `graph/references.py` imports `_is_ascii_alnum`.
  7. **Shared DF threshold helper:** Export `max_allowed_df(num_notes)` returning `max(10, int(num_notes * _MAX_DF_RATIO))` and call it from `_apply_df_filter` (and `export_data.py` in WO-08).
  8. **O(out-degree) scanning + highest-weight edge selection:** In `_scan_target`, replace the O(E) `seen_edges` comprehension with a per-target `best` dict (`src_guid -> (weight, etype)`). Scan `tgt['front']` then `tgt['other']`; keep the match with strictly higher weight (breaking ties in favor of `front` over `other` and full front over sub-phrase). Emit edges from `best`, and if `seen_edges is not None`, add `(tgt_guid, src_guid)` to `seen_edges` for backward compatibility. Update `_find_refs_bruteforce` to pick the highest-weight match across all patterns for each `(tgt, src)` pair as well.

- **Anchors & reference implementations:**
  - **Find 1** (`graph/references.py:52-75`):

    ```python
    # Delimiters for splitting front fields into sub-phrases
    _SPLIT_RE = re.compile(r'[()（）\[\]【】:：\-—–/|,，;；""\"\'?？。！？!、・]')

    # Common Japanese polite/auxiliary sentence-ending fragments that slip under the DF cap
    _CJK_STOP_SUBPHRASES = frozenset(
        {
            'します',
            'ました',
            'ません',
            'でした',
            'です',
            'ます',
            'ている',
            'ていた',
            'ていて',
            'ない',
            'ある',
            'いる',
            'する',
            'こと',
            'もの',
        }
    )
    ```

    **Replace with:**

    ```python
    # Structural variant/gloss delimiters (excludes '-', "'", ',', '，', '、', '・')
    _SPLIT_RE = re.compile(r'[()（）\[\]【】:：—–/|;；""\"?？。！？!]')

    # Parenthetical sense disambiguators stripped before English sub-phrase splitting
    _PAREN_RE = re.compile(r'\([^)]*\)|（[^）]*）')

    # Skip sub-phrase extraction on list/dialogue cards with too many fragments
    _MAX_SUBPHRASES_PER_NOTE = 3

    # Common Japanese polite/auxiliary sentence-ending fragments that slip under the DF cap
    _CJK_STOP_SUBPHRASES = frozenset(
        {
            'します',
            'ました',
            'ません',
            'でした',
            'です',
            'ます',
            'ている',
            'ていた',
            'ていて',
            'あります',
            'ありません',
            'ありました',
            'います',
            'いません',
            'いました',
            'ない',
            'ある',
            'いる',
            'する',
            'こと',
            'もの',
        }
    )
    ```

  - **Find 2** (`graph/references.py:94-108`):

    ```python
    def _is_ascii_alnum(ch):
        """Return True for ASCII letters and digits."""
        return ch.isascii() and ch.isalnum()


    def _has_valid_boundaries(text, start, end, pattern):
        """Reject mid-word substring hits when the pattern edge is ASCII alphanumeric."""
        if not pattern:
            return False
        if _is_ascii_alnum(pattern[0]) and start > 0 and _is_ascii_alnum(text[start - 1]):
            return False
        if _is_ascii_alnum(pattern[-1]) and end < len(text) and _is_ascii_alnum(text[end]):
            return False
        return True
    ```

    **Replace with:**

    ```python
    def max_allowed_df(num_notes):
        """Return the maximum document frequency allowed for a pattern in a deck."""
        return max(10, int(num_notes * _MAX_DF_RATIO))


    def _is_word_char(ch):
        """Return True for non-CJK alphanumeric word characters (Latin, digits, Greek, etc.)."""
        if ch.isascii():
            return ch.isalnum()
        return ch.isalnum() and not _CJK_RE.match(ch)


    def _has_valid_boundaries(text, start, end, pattern):
        """Reject mid-word substring hits when the pattern edge is a non-CJK word character."""
        if not pattern:
            return False
        if _is_word_char(pattern[0]) and start > 0 and _is_word_char(text[start - 1]):
            return False
        if _is_word_char(pattern[-1]) and end < len(text) and _is_word_char(text[end]):
            return False
        return True
    ```

  - **Find 3** (`graph/references.py:153-170`):

    ```python
    def _tokenize_front(front_norm):
    ```

    **Replace `_tokenize_front` with:**

    ```python
    def _tokenize_front(front_norm, is_english=False):
        """Extract candidate sub-phrases from a front field."""
        text = _CLOZE_RE.sub('', front_norm).strip()
        if is_english:
            text = re.sub(r'\s+', ' ', _PAREN_RE.sub(' ', text)).strip()
        parts = _SPLIT_RE.split(text)
        cleaned = []
        for part in parts:
            p = part.strip()
            if not p or p == front_norm or len(p) < _MIN_SUBPHRASE_LEN:
                continue
            cleaned.append(p)
        if len(cleaned) > _MAX_SUBPHRASES_PER_NOTE:
            return set()
        return set(cleaned)
    ```

  - **Find 4** (`graph/references.py:222-270`): Update `_prepare_note_fields` to compute `is_english = '英語' in deck_name`, call `_tokenize_front(front_norm, is_english=is_english)`, and strip `full_fronts` from every note's `subphrases_raw` before returning. Update `_apply_df_filter` to use `cutoff = max_allowed_df(len(note_fields))`.

  - **Find 5** (`graph/references.py:577-620`): Replace `_scan_field_matches` and `_scan_target` with:

    ```python
    def _collect_field_matches(text, tgt_guid, in_front, automaton, guid_by_pattern, best):
        """Scan one field string with boundary checks and record highest-weight match per target."""
        for end_idx, matched in automaton.iter(text):
            start = end_idx - len(matched) + 1
            if not _has_valid_boundaries(text, start, end_idx + 1, matched):
                continue
            for src_guid, is_sub in guid_by_pattern[matched]:
                if src_guid == tgt_guid:
                    continue
                etype = _edge_type(in_front, is_sub)
                weight = EDGE_WEIGHTS[etype]
                prev = best.get(src_guid)
                if prev is None or weight > prev[0]:
                    best[src_guid] = (weight, etype)


    def _scan_target(tgt, automaton, guid_by_pattern, deck_name, edges, seen_edges=None):
        """Scan a single target note against an automaton, appending best edge per cited note."""
        tgt_guid = tgt['guid']
        best = {}
        _collect_field_matches(tgt['front'], tgt_guid, True, automaton, guid_by_pattern, best)
        _collect_field_matches(tgt['other'], tgt_guid, False, automaton, guid_by_pattern, best)
        for src_guid, (weight, etype) in best.items():
            edge_key = (tgt_guid, src_guid)
            if seen_edges is not None:
                if edge_key in seen_edges:
                    continue
                seen_edges.add(edge_key)
            edges.append(
                {
                    'source': tgt_guid,  # Text owner (citing card)
                    'target': src_guid,  # Pattern owner (cited card)
                    'type': etype,
                    'weight': weight,
                    'deck': deck_name,
                }
            )
    ```

    And in `_find_refs_bruteforce` (lines 488–519), scan all `(pattern, is_sub)` entries for a `(tgt, src)` pair and append only the single highest-weight match so brute-force and Aho-Corasick match identically.

- **Worked behavior matrix:**

  | Deck         | Card A front                     | Card B text                      | Expected edge / sub-phrases                         |
  | ------------ | -------------------------------- | -------------------------------- | --------------------------------------------------- |
  | `言語::英語` | `hooch (house)`                  | `big house on the hill`          | No edge (`(house)` stripped; only `hooch` kept)     |
  | `言語::英語` | `house-to-house`                 | `big house`                      | No edge (`-` is not a split delimiter)              |
  | `言語::英語` | `men's room`                     | `three men walked`               | No edge (`'` is not a split delimiter)              |
  | `言語::英語` | `café`                           | `decaféinated` vs `at the café.` | Blocked in `decaféinated`, matched in `at the café` |
  | `言語::日語` | `あなた` + `日本は…、あなた。`   | `あなたが好き`                   | Edge only to `あなた` (full-front ownership)        |
  | `言語::呉語` | `亲属：太太，老爹，亲娘，阿爷`   | `太太`                           | No sub-phrases (comma not split, and >3 cap)        |
  | `金融`       | `群 (group)`                     | `abelian group`                  | Edge to `群 (group)` (parens kept outside English)  |
  | Any          | `alpha (beta)` (front + `alpha`) | front `alpha (beta) test`        | Single edge `front_in_front` weight `3.0` (not 2.0) |

- **Verify:** `make test-py SUITE=graph/tests/test_references.py`

### WO-06 `[low]` Extend example-sentence feedback suppression to `subphrase_in_back` / `subphrase_in_front` (Finding 8)

- **File:** `graph/references.py`
- **Find** (`graph/references.py:123-139`):

  ```python
  def _drop_example_feedback_edges(edges, front_len_by_guid):
      """Drop ``A -> B`` back-edges when ``B -> A`` is a ``front_in_front`` edge and B is longer."""
      front_in_front_pairs = {
          (e['source'], e['target']) for e in edges if e['type'] == 'front_in_front'
      }
      if not front_in_front_pairs:
          return edges

      return [
          e
          for e in edges
          if not (
              e['type'] == 'front_in_back'
              and (e['target'], e['source']) in front_in_front_pairs
              and front_len_by_guid.get(e['target'], 0) > front_len_by_guid.get(e['source'], 0)
          )
      ]
  ```

- **Change:** Include `subphrase_in_front` on the reverse pair and `subphrase_in_back` on the dropped edge:

  ```python
  _FRONT_EDGE_TYPES = frozenset({'front_in_front', 'subphrase_in_front'})
  _BACK_EDGE_TYPES = frozenset({'front_in_back', 'subphrase_in_back'})


  def _drop_example_feedback_edges(edges, front_len_by_guid):
      """Drop ``A -> B`` back-edges when ``B -> A`` is a front-match edge and B is longer."""
      front_match_pairs = {
          (e['source'], e['target']) for e in edges if e['type'] in _FRONT_EDGE_TYPES
      }
      if not front_match_pairs:
          return edges

      return [
          e
          for e in edges
          if not (
              e['type'] in _BACK_EDGE_TYPES
              and (e['target'], e['source']) in front_match_pairs
              and front_len_by_guid.get(e['target'], 0) > front_len_by_guid.get(e['source'], 0)
          )
      ]
  ```

- **Worked behavior matrix:**

  | Edge `A -> B` (`len(A) < len(B)`)          | Reverse edge `B -> A` | Kept? | Reason                                          |
  | ------------------------------------------ | --------------------- | ----- | ----------------------------------------------- |
  | `front_in_back` (`あなた -> sentence`)     | `front_in_front`      | Drop  | Direct word-to-example-sentence trap            |
  | `subphrase_in_back` (`這馬 -> 這馬幾點？`) | `front_in_front`      | Drop  | Real Taiwanese deck trap (rank #4 before fix)   |
  | `front_in_back` (`mitochondria -> ATP`)    | `front_in_back`       | Keep  | Mutual concept definition (`test_biology_deck`) |
  | `front_in_back` (`len(A) == len(B)`)       | `front_in_front`      | Keep  | Equal-length alias pair, not word-vs-sentence   |

- **Verify:** `make test-py SUITE=graph/tests/test_references.py`

### WO-08 `[medium]` Bump cache version to 5, fix `not HAS_AHO` duplicate edges, and align DF-shift check (Findings 1, 2, 3b, 4a, 16)

- **Files:** `graph/references.py`, `graph/export_data.py`, `requirements.txt`, `graph/tests/test_export_data.py`
- **Design rules:**
  1. **Filter `not HAS_AHO` fallback in `find_references_incremental` (`graph/references.py:539-541`):**
     - **Find:**

       ```python
           if not HAS_AHO or len(all_deck_notes) < 2:
               # Fallback: just do full rebuild for this deck
               return find_references_for_deck_only(all_deck_notes, deck_name)
       ```

     - **Change:** Honor the docstring contract ("involving at least one changed node"):

       ```python
           if len(all_deck_notes) < 2 or not changed_guids:
               return []

           if not HAS_AHO:
               full_edges = find_references_for_deck_only(all_deck_notes, deck_name)
               return [
                   e for e in full_edges if e['source'] in changed_guids or e['target'] in changed_guids
               ]
       ```

  2. **Bump `CACHE_VERSION = 5` and require matching `sample_arg` (`graph/export_data.py`):**
     - Define `CACHE_VERSION = 5` at module top next to `PAGERANK_DECIMALS = 10`.
     - In `save_cache`: write `'version': CACHE_VERSION`.
     - In `find_changed_notes`:
       - Return `None` if `not cache or cache.get('version') != CACHE_VERSION`.
       - Return `None` if `sample_arg is not None` and `str(cache.get('sample_arg')) != str(sample_arg)` (treats missing `sample_arg` in a v5 cache as invalid too; only skip when `sample_arg is None`, which keeps direct unit-test calls without `sample_arg` working).
       - Update existing `test_export_data.py` fixtures that pass `'version': 4` to `'version': 5`, and update `test_find_changed_notes_cache_version_mismatch` to verify `'version': 4` now returns `None`.
  3. **Use `max_allowed_df` for DF-cutoff shift detection (`graph/export_data.py:486`):**
     - **Find:**

       ```python
               from graph.references import (
                   _MAX_DF_RATIO,
                   find_references_for_deck_only,
                   find_references_incremental,
               )
       ```

       and

       ```python
                   df_cutoff_shifted = int(old_deck_len * _MAX_DF_RATIO) != int(
                       new_deck_len * _MAX_DF_RATIO
                   )
       ```

     - **Change:** Import `max_allowed_df` instead of `_MAX_DF_RATIO` and check:

       ```python
                   df_cutoff_shifted = max_allowed_df(old_deck_len) != max_allowed_df(new_deck_len)
       ```

     - Update `test_export_data_incremental_rebuilds_deck_on_df_shift_and_recomputes_pr` in `graph/tests/test_export_data.py` to cross the real floor boundary (`old_deck_len = 549` -> `max_allowed_df = 10` vs `new_deck_len = 550` -> `max_allowed_df = 11`, or mock `max_allowed_df`).
  4. **Declare `pyahocorasick>=2.0` in `requirements.txt`:** Under `# Graph Analysis`, add `pyahocorasick>=2.0` so local venvs and CI run O(N) Aho-Corasick instead of O(N^2) brute-force.
  5. **Public-mode cache invariant (verified, no code change needed):** `--public` sets `OUTPUT_FILE = BASE / 'graph/graph_data_public.json'`, which differs from the private cache's `output_file`, forcing a full rebuild; and `if not is_public: save_cache(...)` preserves the private cache. Add a test verifying `--public` never overwrites `.export_cache.json`.

- **Verify:** `make test-py SUITE=graph/tests/test_export_data.py` and `make test-py SUITE=graph/tests/test_references.py`

### WO-12 `[low]` Close unit-test coverage gaps and fix `MockAutomaton` fixture (Finding 18)

- **Files:** `graph/tests/test_references.py`, `graph/tests/test_export_history.py`, `graph/tests/test_pagerank_report.py`, `graph/tests/test_export_data.py`
- **Concrete test additions:**
  1. **`graph/tests/test_references.py`:**
     - Fix `MockAutomaton.iter(string)` (lines 434–438) to yield **all** occurrences via a `while pos != -1` loop (matching real `pyahocorasick` when a valid match follows an invalid mid-word match like `"navigator saw a gator"`).
     - Fix `mock_ahocorasick` fixture teardown (lines 444–453) to save and restore prior `sys.modules.get('ahocorasick')`, `graph.references.ahocorasick`, and `graph.references.HAS_AHO` instead of unconditionally deleting them.
     - Add tests for: English parenthetical stripping (`hooch (house)`), non-splitting on `-` / `'` / `,`, `_MAX_SUBPHRASES_PER_NOTE` cap on list fronts, full-front ownership (`あなた`), accented Latin boundary (`café` vs `decaféinated`), `front_in_front` beating earlier `subphrase_in_front` in Aho-Corasick, `subphrase_in_back` feedback-edge drop (`這馬 -> 這馬幾點？`), `find_references_incremental` `not HAS_AHO` fallback filtering to `changed_guids`, and `max_allowed_df` floor (`< 550` -> `10`, `550` -> `11`).
  2. **`graph/tests/test_export_history.py`** (target >= 95% coverage):
     - Add tests for `--public` writing `history_data_public.json`, `--rollover-hour 0` CLI parsing, skipping unknown `cid` / unknown `nid`, and ignoring note/card records missing `'guid'` or `'nid'`.
  3. **`graph/tests/test_pagerank_report.py`** (target >= 95% coverage):
     - Add tests for `main()` with `--top 2` writing `top_2.md`, `main()` with `--all` writing multiple date files and skipping empty-list dates, `main()` exiting with code `1` when `dates` is empty, skipping `cid` absent from `nodes_by_id`, and keeping a card whose `_normalize_concept(front)` is empty (punctuation-only front).
  4. **`graph/tests/test_export_data.py`:**
     - Update cache version fixtures to `5`, add test that `version: 4` invalidates cache, add test that missing `sample_arg` in v5 cache invalidates when `sample_arg='all'`, and update the DF-shift test to verify `max_allowed_df` boundary behavior (no rebuild for `49 -> 50`, rebuild for `549 -> 550`).

- **Verify:**
  - `make test-py SUITE=graph/tests`
  - `.venv/bin/python3 -m pytest graph/tests -q --cov=graph.builder --cov=graph.references --cov=graph.export_data --cov=graph.export_history --cov=graph.pagerank_report --cov-report=term-missing`

## 6. Ordered execution & acceptance criteria

1. **Step 1 (WO-02):** Edit `graph/builder.py` + `graph/tests/test_builder.py` -> `make test-py SUITE=graph/tests/test_builder.py`.
2. **Step 2 (WO-05 & WO-06):** Edit `graph/references.py` + `graph/tests/test_references.py` -> `make test-py SUITE=graph/tests/test_references.py`. (Known intermediate state: `export_data.py` still references `_MAX_DF_RATIO` until Step 3; keep `_MAX_DF_RATIO` defined in `references.py`.)
3. **Step 3 (WO-08):** Edit `graph/references.py` (`not HAS_AHO` filter), `graph/export_data.py`, `requirements.txt`, `graph/tests/test_export_data.py` -> `make test-py SUITE=graph/tests/test_export_data.py`.
4. **Step 4 (WO-12):** Expand `graph/tests/test_export_history.py` and `graph/tests/test_pagerank_report.py` -> `make test-py SUITE=graph/tests`.
5. **Step 5 (Full verification):** Run `make fmt-py`, `make quality-py`, `make test-py SUITE=graph/tests`, `make docs-check`, `make thinking-check`, and confirm `git diff --stat` touches only the files predicted in §1.

- [ ] WO-02 implemented and `test_builder.py` green
- [ ] WO-05 + WO-06 implemented and `test_references.py` green
- [ ] WO-08 implemented and `test_export_data.py` green
- [ ] WO-12 coverage gaps closed (`export_history.py` & `pagerank_report.py` >= 95%)
- [ ] `make quality-py`, `make test-py SUITE=graph/tests`, `make docs-check`, `make thinking-check` green
- [ ] `git diff --stat` matches §1 predicted scope (zero diff in `js/`, `data/`, `graph/parser.py`, `graph/analyze.py`)
