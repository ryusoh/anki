"""Run the real report and renderer without registering Qt menus or hooks."""

from __future__ import annotations

import copy
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import anki
import aqt
import pytest

with patch.object(aqt.mw, "__bool__", return_value=False), patch.object(anki, "version", "25.02.5"):
    from review_heatmap.activity import ActivityReporter
    from review_heatmap.config import config_defaults
    from review_heatmap.renderer import HeatmapRenderer


class Database:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE cards(id INTEGER PRIMARY KEY, did, queue, due);
            CREATE INDEX ix_cards_sched ON cards(did, queue, due);
            CREATE TABLE revlog(id INTEGER PRIMARY KEY, cid, ease);
            CREATE INDEX ix_revlog_cid ON revlog(cid);
            INSERT INTO cards VALUES (1, 10, 2, 8), (2, 20, 3, 10);
            INSERT INTO revlog VALUES (1700000000000, 1, 3), (1700000000001, 2, 2);
        """)
        self.queries = []

    def all(self, sql, *args):
        self.queries.append(sql)
        self.args = args
        return self.conn.execute(sql, args).fetchall()

    def first(self, sql, *args):
        return self.conn.execute(sql, args).fetchone()

    def scalar(self, sql, *args):
        return self.first(sql, *args)[0]


@pytest.fixture
def heatmap():
    db = Database()
    decks = SimpleNamespace(
        selected_id=10,
        current=lambda: {"id": decks.selected_id},
        get_current_id=lambda: decks.selected_id,
        deck_and_child_ids=lambda did: [did],
        all=lambda: [{"id": 10}, {"id": 20}],
        children=lambda did: [],
    )
    col = SimpleNamespace(
        db=db,
        sched=SimpleNamespace(today=8),
        conf={"rollover": 4},
        decks=decks,
        mod=1,
        v3_scheduler=lambda: True,
    )
    config = copy.deepcopy(config_defaults)
    reporter = ActivityReporter(col, config)
    mw = SimpleNamespace(col=col)
    try:
        yield SimpleNamespace(
            db=db,
            mw=mw,
            config=config,
            reporter=reporter,
            renderer=HeatmapRenderer(mw, reporter, config),
        )
    finally:
        db.conn.close()
