import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from enhance_main_window import navigation


class Tree(list):
    """A mutable stand-in for Anki's protobuf tree."""

    def SerializeToString(self):
        return bytes(self)

    @classmethod
    def FromString(cls, data):
        return cls(data)


@pytest.fixture
def page(monkeypatch, tmp_path):
    conn = sqlite3.connect(tmp_path / "collection.db", isolation_level=None)
    conn.executescript("""
        CREATE TABLE decks(id INTEGER PRIMARY KEY);
        CREATE TABLE cards(did, queue);
        CREATE INDEX ix_cards_sched ON cards(did, queue);
        INSERT INTO decks VALUES (10), (20);
        INSERT INTO cards VALUES (10, 0), (20, 2);
    """)
    db = SimpleNamespace(first=lambda sql, *args: conn.execute(sql, args).fetchone())
    decks = SimpleNamespace(find_deck_in_tree=lambda tree, did: did if did in tree else None)
    col = SimpleNamespace(db=db, decks=decks)
    col.sched = SimpleNamespace(col=col, version=3, today=1)
    window = SimpleNamespace(state="deckBrowser", col=col)
    monkeypatch.setattr(navigation, "mw", window)
    original = Mock(side_effect=lambda sched, did=None: did or Tree([10, 20]))
    try:
        yield window, conn, original
    finally:
        conn.close()


def test_overview_reuses_tree_and_returns_independent_results(page):
    window, _, original = page
    sched = window.col.sched
    navigation.deck_due_tree(sched, _old=original).clear()
    window.state = "overview"
    assert navigation.deck_due_tree(sched, 20, _old=original) == 20
    assert navigation.deck_due_tree(sched, 30, _old=original) is None
    navigation.deck_due_tree(sched, _old=original).clear()
    assert navigation.deck_due_tree(sched, _old=original) == [10, 20]
    original.assert_called_once_with(sched)


def test_rebuild_on_write_external_commit_rollover_or_reopen(page, tmp_path):
    window, conn, original = page
    sched = window.col.sched

    def render():
        navigation.deck_due_tree(sched, 10, _old=original)

    render()
    conn.execute("UPDATE cards SET queue=-2")
    render()
    assert original.call_count == 2
    other = sqlite3.connect(tmp_path / "collection.db", isolation_level=None)
    try:
        other.execute("UPDATE cards SET queue=0")
    finally:
        other.close()
    render()
    assert original.call_count == 3
    sched.today += 1
    render()
    assert original.call_count == 4
    sched.col.db = SimpleNamespace(first=sched.col.db.first)
    render()
    assert original.call_count == 5


@pytest.mark.parametrize("queue", [1, 4])
def test_time_dependent_counts_always_use_native_scheduler(page, queue):
    window, conn, original = page
    conn.execute("UPDATE cards SET queue=? WHERE did=20", (queue,))
    for _ in range(2):
        assert navigation.deck_due_tree(window.col.sched, 10, _old=original) == 10
    assert original.call_count == 2
    original.assert_called_with(window.col.sched, 10)


def test_only_active_navigation_uses_the_cache(page):
    window, _, original = page
    sched = window.col.sched
    window.state = "review"
    navigation.deck_due_tree(sched, 10, _old=original)
    window.state = "deckBrowser"
    sched.version = 2
    navigation.deck_due_tree(sched, 10, _old=original)
    sched.version = 3
    window.col = None
    navigation.deck_due_tree(sched, 10, _old=original)
    assert original.call_count == 3
    original.assert_called_with(sched, 10)


def test_reuse_has_a_fixed_lifetime(monkeypatch, page):
    window, _, original = page
    monkeypatch.setattr(navigation, "monotonic", Mock(side_effect=[0, 29, 30]))
    for _ in range(3):
        navigation.deck_due_tree(window.col.sched, _old=original)
    assert original.call_count == 2
