"""Reuse the native due-count tree between the deck list and overview."""

from time import monotonic

from anki.hooks import wrap
from anki.scheduler.base import SchedulerBase
from aqt import appVersion, mw

from .consts import QUEUE_LRN, QUEUE_PREVIEW
from .overview import _stock_method

# Intraday learning and preview counts can change without a database write.
# The deck subquery lets SQLite probe ix_cards_sched by (did, queue).
_STATE = """
SELECT total_changes(), data_version, EXISTS (
    SELECT 1 FROM cards WHERE did IN (SELECT id FROM decks) AND queue IN (?, ?)
) FROM pragma_data_version
"""


def deck_due_tree(sched, top_deck_id=None, *, _old):
    if (
        sched.version != 3
        or mw.state not in ("deckBrowser", "overview")
        or getattr(mw.col, "sched", None) is not sched
    ):
        return _old(sched, top_deck_id)

    db = sched.col.db
    changes, version, timed = db.first(_STATE, QUEUE_LRN, QUEUE_PREVIEW)
    if timed:
        return _old(sched, top_deck_id)

    key = changes, version, sched.today
    now = monotonic()
    cached = vars(db).get("_enhance_main_window_due_tree")
    if cached and cached[0] == key and now < cached[1]:
        # Both views and their hooks receive mutable protobuf messages.
        tree = cached[2].FromString(cached[3])
    else:
        tree = _old(sched)
        db._enhance_main_window_due_tree = (key, now + 30, type(tree), tree.SerializeToString())

    if top_deck_id:
        return sched.col.decks.find_deck_in_tree(tree, top_deck_id)
    return tree


if appVersion == "25.02.5" and _stock_method(SchedulerBase.deck_due_tree):
    SchedulerBase.deck_due_tree = wrap(SchedulerBase.deck_due_tree, deck_due_tree, "around")
