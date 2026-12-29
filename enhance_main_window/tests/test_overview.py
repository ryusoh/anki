import sqlite3
from types import SimpleNamespace

import pytest

from enhance_main_window import overview


@pytest.fixture
def page():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE cards(did, queue);
        CREATE TEMP TABLE active_decks(id);
        INSERT INTO cards VALUES (10, -1), (11, 2), (20, -3);
    """)

    class Scheduler:
        def have_buried(self):
            return self.congratulations_info()

        def congratulations_info(self):
            conn.executemany("INSERT INTO active_decks VALUES (?)", [(10,), (11,)])
            return False

    Scheduler.have_buried.__module__ = "anki.scheduler.base"
    Scheduler.congratulations_info.__module__ = "anki.scheduler.base"
    decks = SimpleNamespace(get_current_id=lambda: 10, deck_and_child_ids=lambda did: [did, 11])
    db = SimpleNamespace(scalar=lambda sql, *args: conn.execute(sql, args).fetchone()[0])
    col = SimpleNamespace(db=db, decks=decks, sched=Scheduler())
    try:
        yield SimpleNamespace(mw=SimpleNamespace(col=col)), conn
    finally:
        conn.close()


def render(overview):
    return overview.mw.col.sched.have_buried()


def test_bottom_bar_keeps_cache_marker_and_tracks_real_edits(page):
    view, conn = page
    for did, queue, expected in [(11, 2, False), (11, -2, True), (11, -1, False), (10, -3, True)]:
        conn.execute("UPDATE cards SET queue=? WHERE did=?", (queue, did))
        before = conn.total_changes
        assert overview.render_bottom(view, render) is expected
        assert conn.total_changes == before
    assert "have_buried" not in vars(view.mw.col.sched)
    render(view)
    assert conn.total_changes > before


def test_failed_render_restores_scheduler(page):
    view, _ = page
    sched = view.mw.col.sched
    original = sched.have_buried

    def fail(overview):
        assert not render(overview)
        raise RuntimeError("drawing failed")

    with pytest.raises(RuntimeError, match="drawing failed"):
        overview.render_bottom(view, fail)
    assert sched.have_buried == original


@pytest.mark.parametrize("name", ["have_buried", "congratulations_info"])
def test_custom_scheduler_is_preserved(page, name):
    view, _ = page
    sched = view.mw.col.sched

    def custom():
        return True

    setattr(sched, name, custom)
    assert overview.render_bottom(view, render) is True
    assert getattr(sched, name) is custom
