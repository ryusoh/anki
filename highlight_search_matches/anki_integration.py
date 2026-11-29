# Browser table highlighting has been removed as Anki 23.10+ uses native Qt
# rendering (QItemDelegate) which doesn't support HTML in cells.
# The editor highlighting (in editor_integration.py) still works correctly.
#
# What lives here instead: filtering search results. Anki's search matches
# raw field HTML with entities kept, so searching "BSP" false-positives on
# every note containing "&nbsp;". We drop those noise rows from the results.

from __future__ import annotations

from aqt.gui_hooks import browser_did_search

from .core import extract_search_terms, make_real_match_checker

# Anki search wildcards. A term containing one can legitimately match text we
# cannot verify with a literal check, so we never filter such searches.
_WILDCARD_CHARS = ("*", "_")
_CHUNK_SIZE = 900


def _match_notes_by_id(col, note_ids: list[int], matcher) -> dict[int, bool]:
    """Fetch raw note fields in batched SQL chunks and evaluate `matcher` once per note."""
    match_by_note_id: dict[int, bool] = {}
    unique_nids = list(dict.fromkeys(note_ids))
    for i in range(0, len(unique_nids), _CHUNK_SIZE):
        chunk = unique_nids[i : i + _CHUNK_SIZE]
        id_list = ",".join(str(int(nid)) for nid in chunk)
        rows = col.db.all(f"select id, flds from notes where id in ({id_list})")
        for nid, flds in rows:
            match_by_note_id[nid] = matcher(flds)
    return match_by_note_id


def _map_cards_to_notes(col, card_ids: list[int]) -> dict[int, int]:
    """Resolve card IDs to note IDs in batched SQL chunks."""
    card_to_note: dict[int, int] = {}
    for i in range(0, len(card_ids), _CHUNK_SIZE):
        chunk = card_ids[i : i + _CHUNK_SIZE]
        id_list = ",".join(str(int(cid)) for cid in chunk)
        rows = col.db.all(f"select id, nid from cards where id in ({id_list})")
        for cid, nid in rows:
            card_to_note[cid] = nid
    return card_to_note


def on_browser_did_search_filter(search_context) -> None:
    """Drop result rows whose note only matches inside HTML entities/tags."""
    try:
        ids = search_context.ids
        if not ids:
            return
        terms = extract_search_terms(search_context.search)
        if not terms:
            return
        if any(char in term for term in terms for char in _WILDCARD_CHARS):
            return

        browser = search_context.browser
        col = browser.col
        notes_mode = bool(browser.table.is_notes_mode())
        matcher = make_real_match_checker(terms)

        if notes_mode:
            match_by_note_id = _match_notes_by_id(col, ids, matcher)
            kept = [item_id for item_id in ids if match_by_note_id.get(item_id, True)]
        else:
            card_to_note = _map_cards_to_notes(col, ids)
            match_by_note_id = _match_notes_by_id(col, list(card_to_note.values()), matcher)
            kept = [
                item_id
                for item_id in ids
                if item_id not in card_to_note or match_by_note_id.get(card_to_note[item_id], True)
            ]

        if len(kept) != len(ids):
            search_context.ids = kept
    except Exception as e:
        # Filtering is best-effort; never break the browser search.
        print(f"[hsm] search result filter error: {e}")


def init_addon():
    browser_did_search.append(on_browser_did_search_filter)
