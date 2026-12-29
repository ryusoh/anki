from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest


def test_history_seeks_by_day_and_preserves_limits(heatmap):
    first = 1700000000000
    db = heatmap.db
    db.conn.executemany(
        "INSERT INTO revlog VALUES (?, ?, ?)",
        [(first + 2, 3, 0), (first + 3, 3, 1), (first + 86400000 * 10, 1, 1)],
    )
    reporter = heatmap.reporter
    history = reporter._cards_done()
    assert [n for _, n in history] == [3, 1]
    # Anki 25.02.5 clears the undo stack for queries beginning with WITH.
    assert db.queries[-1].lstrip().upper().startswith("SELECT ")
    plan = db.conn.execute("EXPLAIN QUERY PLAN " + db.queries[-1], db.args).fetchall()
    assert any("SEARCH revlog USING INTEGER PRIMARY KEY" in row[-1] for row in plan)
    assert reporter._cards_done(start=first // 1000 + 1) == history[-1:]
    assert reporter._cards_done(start=first // 1000 + 8640000) == []
    heatmap.config["synced"]["limresched"] = False
    assert reporter._cards_done()[0][1] == 4
    heatmap.config["synced"]["limcdel"] = True
    assert reporter._cards_done()[0][1] == 2
    heatmap.config["synced"]["limdecks"] = [20]
    assert reporter._cards_done()[0][1] == 1
    db.conn.execute("DELETE FROM revlog")
    assert reporter.get_report() is None


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="tzset unavailable")
@pytest.mark.parametrize(
    "zone", ["Asia/Shanghai", "America/New_York", "America/Havana", "Asia/Kathmandu"]
)
def test_local_dates_at_rollover_and_clock_changes(heatmap, monkeypatch, zone):
    db = heatmap.db
    db.conn.execute("DELETE FROM revlog")
    rows = []
    for month, day in [(3, 10), (11, 3)]:
        midnight = int(datetime(2024, month, day, tzinfo=timezone.utc).timestamp()) * 1000
        for minutes in range(-720, 2161, 15):
            rows.extend([(midnight + minutes * 60000 + delta, 1, 3) for delta in (-1, 0)])
    db.conn.executemany("INSERT INTO revlog VALUES (?, ?, ?)", rows)
    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", zone)
            time.tzset()
            expected = db.all("""
                SELECT CAST(strftime('%s',id/1000-14400,'unixepoch','localtime','start of day') AS int),count(*)
                FROM revlog GROUP BY 1 ORDER BY 1
            """)
            assert [tuple(row) for row in heatmap.reporter._cards_done()] == expected
    finally:
        time.tzset()


def test_forecast_uses_due_range_with_exclusive_stop(heatmap):
    db = heatmap.db
    db.conn.executescript("""
        INSERT INTO cards VALUES (3, 10, 3, 10), (4, 20, 0, 10), (5, 10, 2, 7);
    """)
    today = heatmap.reporter._today
    future = today + 2 * 86400
    assert [tuple(row) for row in heatmap.reporter._cards_due(today, future)] == [(today, -1)]
    assert [tuple(row) for row in heatmap.reporter._cards_due(today + 1, future + 1)] == [
        (future, -2)
    ]
    assert [tuple(row) for row in heatmap.reporter._cards_due(current_deck_only=True)] == [
        (today - 86400, -1),
        (today, -1),
        (future, -1),
    ]
    assert "GROUP BY due" in db.queries[-1]


def test_deck_history_uses_ranges_only_for_broad_selections(heatmap):
    db = heatmap.db
    db.conn.execute("INSERT INTO revlog VALUES (1700000000002, 2, 3)")
    report = heatmap.reporter
    assert report._cards_done(current_deck_only=True)[0][1] == 1
    assert "WITH RECURSIVE" in db.queries[-1]
    db.conn.executemany("INSERT INTO cards VALUES (?,20,2,8)", [(i,) for i in range(3, 11)])
    assert report._cards_done(current_deck_only=True)[0][1] == 1
    assert "JOIN cards" in db.queries[-1]
    heatmap.mw.col.decks.selected_id = 20
    assert report._cards_done(current_deck_only=True)[0][1] == 2
    assert "WITH RECURSIVE" in db.queries[-1]
