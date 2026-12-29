"""Refresh changed local add-ons on a click of Anki's Sync with AnkiWeb button."""

from __future__ import annotations

import html
import logging
from typing import Any

import aqt  # type: ignore
from aqt import gui_hooks  # type: ignore
from aqt.utils import tooltip  # type: ignore

from .reload import ReloadSession, Result

logger = logging.getLogger(__name__)
_session: ReloadSession | None = None
_pending: object | None = None


def on_window_ready() -> None:
    global _session
    try:
        _session = ReloadSession(aqt.mw.addonManager)
    except Exception:
        logger.exception("Could not snapshot local add-ons")


def _notify(result: Result) -> None:
    lines = []
    for label, names in (
        ("再読み込みしました", result.updated),
        ("整理中のため、次の手動同期で再試行します", getattr(result, "busy", [])),
        ("次回の Anki 起動時に反映", result.restart),
        ("再読み込みに失敗しました", result.failed),
    ):
        if names:
            lines.append(f"{label}（{html.escape('、'.join(names))}）")
    if lines:
        tooltip("<br>".join(lines), period=5000)


def cancel_pending() -> None:
    global _pending
    _pending = None


def _schedule(mw: Any) -> None:
    global _pending
    token = _pending = object()

    def refresh() -> None:
        if _pending is token and _session is not None and mw.col is not None:
            cancel_pending()
            try:
                _notify(_session.reload_changed(mw.addonManager))
            except Exception:
                logger.exception("Could not refresh local add-ons")

    # The bridge dispatches the native command after this filter returns.
    # Anki's one-shot waits for progress dialogs to finish.
    mw.progress.single_shot(0, refresh)


def on_message(handled: tuple[bool, Any], message: str, context: Any) -> tuple[bool, Any]:
    if handled[0] or message != "sync" or _session is None:
        return handled
    try:
        mw = aqt.mw
        if mw and mw.col is not None and getattr(context, "toolbar", None) is mw.toolbar:
            _schedule(mw)
    except Exception:
        cancel_pending()
        logger.exception("Could not schedule add-on reload")
    return handled


gui_hooks.main_window_did_init.append(on_window_ready)
gui_hooks.profile_will_close.append(cancel_pending)
gui_hooks.webview_did_receive_js_message.append(on_message)
