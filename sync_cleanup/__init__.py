"""Refresh Anki's main WebViews and collect unreachable objects after manual sync."""

from __future__ import annotations

import logging

import aqt  # type: ignore
from aqt import gui_hooks  # type: ignore

from .cleanup import SyncCleanup
from .review import ReviewRefresh

_cleanup = SyncCleanup()
_review = ReviewRefresh(gui_hooks.reviewer_did_answer_card)
logger = logging.getLogger(__name__)


def on_profile_open() -> None:
    # Anki checks this same condition immediately after profile_did_open.
    _cleanup.profile_opened(auto_sync=aqt.mw.can_auto_sync())


def on_profile_close() -> None:
    _cleanup.profile_closed()
    _review.cancel()


def on_sync_start() -> None:
    _review.cancel()
    _cleanup.sync_started()


def on_sync_finish() -> None:
    mw = aqt.mw
    if not _cleanup.sync_finished(mw):
        return
    try:
        _review.prepare(mw)
        # Anki's subsequent reset refreshes decks/overview and their bottom
        # bars. Its toolbar.redraw() only updates status on the existing page.
        mw.toolbar.draw()
    except Exception:
        logger.exception("Could not refresh the main WebViews after sync")


gui_hooks.profile_did_open.append(on_profile_open)
gui_hooks.profile_will_close.append(on_profile_close)
gui_hooks.reviewer_will_end.append(_review.cancel)
gui_hooks.reviewer_did_show_question.append(_review.question_shown)
gui_hooks.sync_will_start.append(on_sync_start)
gui_hooks.sync_did_finish.append(on_sync_finish)
