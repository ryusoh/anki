from unittest.mock import MagicMock, patch

from highlight_search_matches.anki_integration import (
    init_addon,
    on_browser_did_search_filter,
)


def _make_context(search, ids, notes_by_item, notes_mode=False):
    """Build a SearchContext mock backed by batched col.db.all queries."""
    ctx = MagicMock()
    ctx.search = search
    ctx.ids = ids
    ctx.browser.table.is_notes_mode.return_value = notes_mode

    notes_by_nid = {note.id: note for note in notes_by_item.values()}
    card_to_nid = {item_id: note.id for item_id, note in notes_by_item.items()}

    def db_all(sql):
        id_part = sql.split("(", 1)[1].rsplit(")", 1)[0]
        wanted = [int(x) for x in id_part.split(",") if x.strip()]
        sql_lower = sql.lower()
        if "from cards" in sql_lower:
            return [(cid, card_to_nid[cid]) for cid in wanted if cid in card_to_nid]
        return [
            (nid, "\x1f".join(notes_by_nid[nid].fields)) for nid in wanted if nid in notes_by_nid
        ]

    ctx.browser.col.db.all.side_effect = db_all
    return ctx


def _note(note_id, fields):
    note = MagicMock()
    note.id = note_id
    note.fields = fields
    return note


def test_filter_drops_entity_only_matches_cards_mode():
    ctx = _make_context(
        "BSP",
        ids=[11, 22],
        notes_by_item={
            11: _note(1, ["BSP tree"]),
            22: _note(2, ["word1&nbsp;word2"]),
        },
    )
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [11]
    assert not ctx.browser.col.get_card.called
    assert not ctx.browser.col.get_note.called


def test_filter_drops_entity_only_matches_notes_mode():
    ctx = _make_context(
        "BSP",
        ids=[1, 2],
        notes_by_item={
            1: _note(1, ["word1&nbsp;word2"]),
            2: _note(2, ["a BSP here"]),
        },
        notes_mode=True,
    )
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [2]
    assert not ctx.browser.col.get_card.called
    assert not ctx.browser.col.get_note.called
    assert ctx.browser.col.db.all.call_count == 1


def test_filter_skips_when_no_plain_terms():
    ctx = _make_context("deck:Default", ids=[11], notes_by_item={})
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [11]
    assert not ctx.browser.col.db.all.called


def test_filter_skips_wildcard_terms():
    # "BS*" can match text we cannot verify literally — never drop results
    ctx = _make_context("BS*", ids=[11], notes_by_item={11: _note(1, ["BSD"])})
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [11]
    assert not ctx.browser.col.db.all.called


def test_filter_skips_empty_ids():
    ctx = _make_context("BSP", ids=None, notes_by_item={})
    on_browser_did_search_filter(ctx)
    assert ctx.ids is None


def test_filter_survives_exceptions():
    ctx = _make_context("BSP", ids=[11, 22], notes_by_item={})
    ctx.browser.col.db.all.side_effect = Exception("db error")
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [11, 22]


def test_filter_drops_every_card_of_a_noise_note_without_refetching_note():
    shared = _note(1, ["word1&nbsp;word2"])
    ctx = _make_context("BSP", ids=[11, 22], notes_by_item={11: shared, 22: shared})
    on_browser_did_search_filter(ctx)
    assert ctx.ids == []
    # One batched query for cards->nid and one batched query for unique notes
    assert ctx.browser.col.db.all.call_count == 2
    notes_sql = ctx.browser.col.db.all.call_args_list[1][0][0]
    assert "(1)" in notes_sql


def test_filter_chunks_large_id_lists():
    ids = list(range(1, 1001))
    notes = {i: _note(i, ["BSP" if i % 2 == 0 else "&nbsp;"]) for i in ids}
    ctx = _make_context("BSP", ids=ids, notes_by_item=notes, notes_mode=True)
    on_browser_did_search_filter(ctx)
    assert len(ctx.ids) == 500
    assert ctx.browser.col.db.all.call_count == 2


def test_filter_fails_open_for_missing_db_rows():
    ctx = _make_context("BSP", ids=[11, 99], notes_by_item={11: _note(1, ["&nbsp;"])})
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [99]


def test_init_addon_registers_hook():
    with patch('highlight_search_matches.anki_integration.browser_did_search', MagicMock()) as hook:
        init_addon()
        hook.append.assert_called_once_with(on_browser_did_search_filter)


def test_filter_no_changes_when_kept_equals_ids():
    # If all items match exactly, the context ids list should remain unchanged
    ctx = _make_context(
        "BSP",
        ids=[11],
        notes_by_item={
            11: _note(1, ["BSP tree"]),
        },
    )
    original_ids = list(ctx.ids)
    on_browser_did_search_filter(ctx)
    assert ctx.ids == original_ids


def test_search_handoff_contains_only_kept_fronts_by_result_id():
    shared = _note(1, ["front", "BSP"])
    ctx = _make_context("BSP", [11, 12, 22], {11: shared, 12: shared, 22: _note(2, ["&nbsp;"])})
    on_browser_did_search_filter(ctx)
    assert ctx.ids == [11, 12]
    assert ctx._anki_search_fronts == (ctx.browser.col, False, "BSP", {11: "front", 12: "front"})
    ctx.search = "B*"
    on_browser_did_search_filter(ctx)
    assert "_anki_search_fronts" not in vars(ctx)
