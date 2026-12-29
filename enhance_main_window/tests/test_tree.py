from unittest.mock import MagicMock, patch

import pytest

import enhance_main_window.tree as tree


@pytest.fixture(autouse=True)
def mock_anki_modules():
    tree.values.clear()
    tree.times.clear()

    with patch("enhance_main_window.tree.mw") as mw:
        # Mock configuration for computeValues
        mw.col.get_config.return_value = 1000
        mw.col.sched.today = 500
        mw.col.sched.day_cutoff = 100000

        # We need a mock for db.all
        yield mw


def test_computeValues(mock_anki_modules):
    def mock_db_all(query):
        if "from cards " in query.lower():
            # Match number of aggregates
            # There are 19 conditions for cards, and 2 for revlog ...
            # It groups by table, so counting the SUM( aggregates works.
            num_selects = query.count("SUM(")
            return [[123] + [2] * num_selects]  # did=123, val=2 for all columns
        elif "revlog" in query.lower():
            num_selects = query.count("SUM(")
            return [[456] + [3] * num_selects]
        return []

    mock_anki_modules.col.db.all.side_effect = mock_db_all

    tree.computeValues()

    assert "cards" in tree.values
    assert tree.values["cards"][123] == 2
    assert tree.values["repeated"][456] == 3


def test_computeTime(mock_anki_modules):
    mock_anki_modules.col.db.all.return_value = [[123, 4000]]
    tree.computeTime()
    assert tree.times[123] == 4000


def test_computeValues_None_or_zero(mock_anki_modules):
    def mock_db_all(query):
        if "from cards " in query.lower():
            num_selects = query.count("SUM(")
            return [[123] + [0, None] * (num_selects // 2) + [0] * (num_selects % 2)]
        return []

    mock_anki_modules.col.db.all.side_effect = mock_db_all
    tree.computeValues()
    for _name, did_dict in tree.values.items():
        assert 123 not in did_dict


def test_deck_aggregates_refresh_after_writes_and_study_day(mock_anki_modules):
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    with closing(sqlite3.connect(":memory:")) as conn:
        conn.executescript("""
            CREATE TABLE cards(id INTEGER PRIMARY KEY, nid, did, queue, due);
            CREATE TABLE notes(id INTEGER PRIMARY KEY, tags);
            CREATE TABLE revlog(id INTEGER PRIMARY KEY, cid);
            CREATE INDEX ix_revlog_cid ON revlog(cid);
            INSERT INTO notes VALUES (1, ' marked ');
            INSERT INTO cards VALUES (10, 1, 3, 2, 501), (11, 1, 4, 2, 490);
            INSERT INTO revlog VALUES (1,10), (2,10), (3,12);
        """)
        scans = []

        def all_rows(query):
            scans.append(query)
            return conn.execute(query).fetchall()

        db = SimpleNamespace(
            all=all_rows,
            list=lambda query: [r[0] for r in all_rows(query)],
            first=lambda query: conn.execute(query).fetchone(),
        )
        mock_anki_modules.col.db = db
        required = {"review due", "repeated"}
        for _ in range(2):
            tree.computeValues(required)
            assert tree.values["repeated"] == {3: 2}
            assert tree.values["review due"] == {4: 1}
            assert tree.NoteIndex(db, required, True).marked_decks == {3, 4}
        assert len(scans) == 3
        mock_anki_modules.col.sched.today = 501
        tree.computeValues(required)
        assert tree.values["review due"] == {3: 1, 4: 1}
        conn.execute("UPDATE notes SET tags = ''")
        conn.execute("UPDATE cards SET did=4 WHERE id=10")
        conn.execute("INSERT INTO revlog VALUES (4, 11)")
        tree.computeValues(required)
        assert tree.values["repeated"] == {4: 3}
        assert not tree.NoteIndex(db, required, True).marked_decks
