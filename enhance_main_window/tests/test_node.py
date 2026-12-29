from __future__ import annotations

import json
import re
import sqlite3
import weakref
from pathlib import Path
from types import SimpleNamespace

import pytest

from enhance_main_window import config, node, tree


class Database:
    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.executescript("""
            CREATE TABLE cards (id INTEGER PRIMARY KEY, did, nid, queue, due, flags, left, mod, ivl);
            CREATE TABLE notes (id INTEGER PRIMARY KEY, tags);
            CREATE TABLE revlog (id INTEGER PRIMARY KEY, cid);
            INSERT INTO notes VALUES (10, ' Marked '), (20, ' marked notMain '), (30, ' leech ');
            INSERT INTO cards VALUES
                (1, 2, 10, 0, 0, 0, 0, 0, 0),
                (2, 2, 10, 0, 0, 0, 0, 0, 0),
                (3, 3, 20, 0, 0, 0, 0, 0, 0),
                (4, 4, 30, 0, 0, 0, 0, 0, 0);
        """)
        self.queries = []

    def all(self, query, *args):
        self.queries.append(query)
        return self.connection.execute(query, args).fetchall()

    def list(self, query, *args):
        return [row[0] for row in self.all(query, *args)]


def deck(did, *children):
    return SimpleNamespace(
        name=f"Deck {did}",
        deck_id=did,
        review_count=0,
        learn_count=0,
        new_count=0,
        children=children,
    )


@pytest.fixture
def browser(monkeypatch):
    db = Database()
    decks = SimpleNamespace(
        get=lambda did: dict(id=did, name=f"Deck {did}", dyn=False, collapsed=False),
        parents=lambda did: [],
    )
    col = SimpleNamespace(
        db=db,
        decks=decks,
        sched=SimpleNamespace(day_cutoff=100000, today=10),
        get_config=lambda k: 0,
    )
    mw = SimpleNamespace(col=col)
    monkeypatch.setattr(node, "mw", mw)
    monkeypatch.setattr(tree, "mw", mw)
    options = json.loads(Path(config.__file__).with_name("config.json").read_text())
    options["columns"] = [
        {"name": "cards", "header": "Cards", "color": "blue"},
        {"name": "notes", "present": False},
    ]
    options["do color marked"] = True
    options["marked background color"] = "gold"
    monkeypatch.setattr(config, "userOption", options)
    monkeypatch.setattr(config, "fromName", None)

    class Browser:
        render = node.renderDeckTree
        _renderDeckTree = node.renderDeckTree

        def _topLevelDragRow(self):
            return ""

        def _deckRow(self, row, depth, count):
            self.last_row = weakref.ref(row)
            return row.htmlRow(self, depth, count)

    try:
        yield Browser(), db, options
    finally:
        db.connection.close()


def test_hidden_note_columns_only_query_marked_decks_once(browser):
    view, db, _ = browser
    html = view.render(SimpleNamespace(children=[deck(2), deck(3), deck(4)]))
    assert html.count("background-color:gold") == 1
    assert html.index("background-color:gold") < html.index("Deck 2")
    assert len(db.queries) == 2  # Card counts and marked decks.
    assert not any("revlog" in query or "flags" in query for query in db.queries)
    assert not any("leech" in query.lower() for query in db.queries)


def test_render_releases_nodes_and_refreshes_counts_on_reused_tree(browser):
    view, db, _ = browser
    top = SimpleNamespace(children=[deck(2)])
    assert "background-color:gold" in view.render(top)
    assert view.last_row() is None
    db.connection.execute("UPDATE notes SET tags = '' WHERE id = 10")
    assert "background-color:gold" not in view.render(top)


def test_visible_note_columns_count_unique_notes_and_preserve_exclusions(browser):
    view, db, options = browser
    options["columns"] = [
        dict(name=name, color="blue", subdeck=True) for name in ("notes/cards", "marked", "leech")
    ]
    db.connection.execute("INSERT INTO cards VALUES (5, 3, 10, 0, 0, 0, 0, 0, 0)")
    html = view.render([deck(2, deck(3), deck(4))])
    # One note appears on three cards in two decks. The notMain tag excludes the other mark.
    assert re.findall(r"color = 'blue'>\s*([0-9/]+)", html)[:3] == ["3/5", "1", "1"]
    assert len(db.queries) == 3  # Card counts, note IDs and tag membership.


def test_bar_dependencies_and_new_column_settings_apply_on_each_render(browser):
    view, db, options = browser
    options["do color marked"] = False
    view.render([deck(2)])
    assert len(db.queries) == 1

    db.queries.clear()
    db.connection.execute("INSERT INTO revlog VALUES (999999999, 1)")
    options["columns"] = [
        dict(name="bar", names=["marked", "repeated"], color="blue"),
        dict(name="marked", present=False, color="gold"),
        dict(name="repeated", present=False, color="blue"),
    ]
    html = view.render([deck(2)])
    assert "1: Number of marked note" in html
    assert "1: Number of time" in html
    assert len(db.queries) == 4


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        ("reviewed today/repeated today", "1/2"),
        ("mature/young", "1/"),
        ("today", "1"),
        ("flags", "1///"),
    ],
)
def test_derived_columns_include_their_hidden_inputs(browser, column, expected):
    view, db, options = browser
    options["columns"] = [dict(name=column, color="blue", overlay=False)]
    db.connection.executescript("""
        UPDATE cards SET queue = 2, ivl = 30, due = 40 WHERE id = 1;
        UPDATE cards SET queue = 1, flags = 1 WHERE id = 2;
        INSERT INTO revlog VALUES (999999999, 1), (999999998, 2);
    """)
    html = view.render([deck(2)])
    cell = html.split("color = 'blue'>", 1)[1].split("</td>", 1)[0]
    assert re.sub(r"<[^>]+>", "", cell).strip() == expected
