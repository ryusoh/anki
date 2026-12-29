"""Keep overview navigation from invalidating collection-wide add-on caches."""

import json

from anki.hooks import wrap
from aqt import appVersion
from aqt.overview import Overview

from .consts import QUEUE_SCHED_BURIED, QUEUE_USER_BURIED


def _stock_method(method):
    return getattr(method, "__module__", None) == "anki.scheduler.base" and not hasattr(
        method, "__wrapped__"
    )


def render_bottom(overview, _old):
    """Use a read-only buried-card check for the duration of the bottom bar render."""
    col = overview.mw.col
    sched = col.sched
    if (
        "have_buried" in vars(sched)
        or not _stock_method(sched.have_buried)
        or not _stock_method(sched.congratulations_info)
    ):
        return _old(overview)

    def have_buried():
        # Anki's congratulations_info() populates temp.active_decks, advancing
        # total_changes() even when no cards, notes or review history changed.
        dids = col.decks.deck_and_child_ids(col.decks.get_current_id())
        return bool(
            col.db.scalar(
                """SELECT EXISTS (
                    SELECT 1 FROM cards WHERE did IN (SELECT value FROM json_each(?))
                    AND queue IN (?, ?)
                )""",
                json.dumps(dids),
                QUEUE_SCHED_BURIED,
                QUEUE_USER_BURIED,
            )
        )

    sched.have_buried = have_buried
    try:
        return _old(overview)
    finally:
        if vars(sched).get("have_buried") is have_buried:
            del sched.have_buried


if appVersion == "25.02.5":
    Overview._renderBottom = wrap(Overview._renderBottom, render_bottom, "around")
