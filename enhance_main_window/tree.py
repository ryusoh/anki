from __future__ import annotations

from collections import defaultdict
from typing import Any

from anki.utils import int_time
from aqt import mw

from .consts import *
from .debug import debug

# Associate [column name][deck id name] to some value corresponding to
# the number of card of this deck in this column
values: dict[str, dict] = dict()


def _deck_rows(db, slot: str, query: str):
    """Keep only the latest small result per aggregate on the open collection."""
    if not hasattr(db, "first"):
        return db.all(query)
    # The SQL includes the applicable study day, learning cutoff and column selection.
    state = db.first("SELECT total_changes(), data_version FROM pragma_data_version")
    cache = vars(db).setdefault("_enhance_main_window_rows", {})
    key = (state, query)
    if slot not in cache or cache[slot][0] != key:
        cache[slot] = (key, db.all(query))
    return cache[slot][1]


def required_counts(columns) -> set[str]:
    """Expand visible columns, including bar segments, paired values and row styling."""
    # Percentages, empty-deck styling and the review split use these totals.
    names = {"cards", "unseen", "review due"}
    for column in columns:
        if not column.get("present", True):
            continue
        name = column["name"]
        if name == "bar":
            names.update(column.get("names", []))
        else:
            names.update(name.split("/"))

    if names.intersection({"flags", "all flags"}):
        names.update(f"flag {i}" for i in range(5))
    if names.intersection({"today", "cards seen today"}) or any(
        name.startswith("learning ") for name in names
    ):
        names.add("learning now")
    return names


def computeValues(required: set[str] | None = None):
    debug("Compute values")
    cutoff = int_time() + mw.col.get_config('collapseTime')
    today = mw.col.sched.today
    tomorrow = today + 1
    yesterdayLimit = (mw.col.sched.day_cutoff - 86400) * 1000
    debug(f"Yesterday limit is {yesterdayLimit}")
    queriesCardCount = [(f"flag {i}", f"(flags & 7) == {i}", "", "") for i in range(5)] + [
        ("due tomorrow", f"queue in ({QUEUE_REV},{QUEUE_DAY_LRN}) and due = {tomorrow}", "", ""),
        ("learning now from today", f"queue = {QUEUE_LRN} and due <= {cutoff}", "", ""),
        ("learning today from past", f"queue = {QUEUE_DAY_LRN} and due <= {today}", "", ""),
        ("learning later today", f"queue = {QUEUE_LRN} and due > {cutoff}", "", ""),
        ("learning future", f"queue = {QUEUE_DAY_LRN} and due > {today}", "", ""),
        ("learning today repetition from today", f"queue = {QUEUE_LRN}", "left/1000", ""),
        ("learning today repetition from past", f"queue = {QUEUE_DAY_LRN}", "left/1000", ""),
        ("learning repetition from today", f"queue = {QUEUE_LRN}", "mod%1000", ""),
        ("learning repetition from past", f"queue = {QUEUE_DAY_LRN}", "mod%1000", ""),
        ("review due", f"queue = {QUEUE_REV} and due <= {today}", "", ""),
        ("reviewed today", f"queue = {QUEUE_REV} and due>0 and due-ivl = {today}", "", ""),
        (
            "repeated today",
            f"revlog.id>{yesterdayLimit}",
            "",
            "revlog inner join cards on revlog.cid = cards.id",
        ),
        ("repeated", "", "", "revlog inner join cards on revlog.cid = cards.id"),
        ("unseen", f"queue = {QUEUE_NEW_CRAM}", "", ""),
        ("buried", f"queue = {QUEUE_USER_BURIED}  or queue = {QUEUE_SCHED_BURIED}", "", ""),
        ("suspended", f"queue = {QUEUE_SUSPENDED}", "", ""),
        ("cards", "", "", ""),
        ("undue", f"queue = {QUEUE_REV} and due >  {today}", "", ""),
        ("mature", f"queue = {QUEUE_REV} and ivl >= 21", "", ""),
        ("young", f"queue = {QUEUE_REV} and 0<ivl and ivl <21", "", ""),
    ]

    # Group queries by table
    queries_by_table: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for name, condition, addend, table in queriesCardCount:
        # DeckNode builds derived columns from these keys, even when hidden.
        values[name] = {}
        if required is not None and name not in required:
            if not (name.startswith("learning ") and "learning now" in required):
                continue
        queries_by_table[table or "cards"].append((name, condition, addend))

    for table, query_list in queries_by_table.items():
        select_parts = ["did"]
        for _idx, (_name, condition, addend) in enumerate(query_list):
            expr = addend if addend else "1"
            if condition:
                select_parts.append(f"SUM(CASE WHEN {condition} THEN {expr} ELSE NULL END)")
            else:
                select_parts.append(f"SUM({expr})")

        query = f"SELECT {', '.join(select_parts)} FROM {table} GROUP BY did"
        if len(query_list) == 1 and query_list[0][0] == "repeated":
            # Count each card's contiguous index entries before grouping by deck.
            query = (
                "SELECT did, SUM((SELECT COUNT(*) FROM revlog WHERE cid = cards.id)) "
                "FROM cards GROUP BY did"
            )
        results = _deck_rows(mw.col.db, table, query)
        debug(f"""For table {table}: query "{query}".""")

        for row in results:
            did = row[0]
            for idx, (name, _condition, _addend) in enumerate(query_list):
                val = row[idx + 1]
                if val is not None and val > 0:
                    debug(f"In deck {did} there are {val} cards of kind {name}")
                    values[name][did] = val


times: dict[int, Any] = {}


def computeTime(required: set[str] | None = None):
    times.clear()
    if required is not None and "learning now" not in required:
        return
    for did, time in _deck_rows(
        mw.col.db,
        "time",
        f"select did,min(case when queue = {QUEUE_LRN} then due else null end) from cards group by did",
    ):
        times[did] = time


class NoteIndex:
    """Note IDs for one deck tree render, including any visible progress bars."""

    def __init__(self, db, required: set[str], color_marked: bool):
        self.by_deck: dict[int, set[int]] = defaultdict(set)
        self.marked: set[int] = set()
        self.leech: set[int] = set()
        self.marked_decks: set[int] = set()

        if required.intersection({"notes", "marked", "leech"}):
            self._load_counts(db)
        elif color_marked:
            query = """
                SELECT DISTINCT did FROM cards WHERE nid IN (
                    SELECT id FROM notes WHERE tags LIKE '%marked%' AND tags NOT LIKE '%notMain%'
                )
            """
            self.marked_decks.update(row[0] for row in _deck_rows(db, "marked", query))

    def _load_counts(self, db):
        for did, nid in db.all("SELECT did, nid FROM cards"):
            self.by_deck[did].add(nid)
        for nid, marked, leech in db.all(
            """SELECT id, tags LIKE '%marked%', tags LIKE '%leech%' FROM notes
            WHERE (tags LIKE '%marked%' OR tags LIKE '%leech%') AND tags NOT LIKE '%notMain%'"""
        ):
            if marked:
                self.marked.add(nid)
            if leech:
                self.leech.add(nid)
