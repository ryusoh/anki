from __future__ import annotations

from typing import Any

from .chromium import ChromiumCleanup


class SyncCleanup:
    def __init__(self) -> None:
        self._chromium = ChromiumCleanup()
        self._active = False
        self._skip_startup = False
        self._requested = False
        self._pending: object | None = None

    def profile_opened(self, *, auto_sync: bool) -> None:
        self._active = True
        self._skip_startup = auto_sync

    def profile_closed(self) -> None:
        self._active = False
        self._requested = False
        self._pending = None
        # An object created before the Chromium update has no helper to cancel.
        if hasattr(self, "_chromium"):
            self._chromium.cancel()

    def sync_started(self) -> None:
        if hasattr(self, "_chromium"):
            self._chromium.cancel()
        self._pending = None
        self._requested = self._active and not self._skip_startup
        self._skip_startup = False

    def sync_finished(self, mw: Any) -> bool:
        """Return whether this completion belongs to a live manual sync."""
        if not self._requested:
            return False
        self._requested = False
        if mw is None or mw.col is None:
            return False

        token = self._pending = object()

        def collect() -> None:
            if self._pending is token and mw.col is not None:
                # Load the platform-specific structures only when a report is needed.
                from . import memory

                report = memory.MemoryReport(
                    mw, lambda: self._pending is token and mw.col is not None
                )
                mw.garbage_collect_now()
                if not hasattr(self, "_chromium"):
                    self._chromium = ChromiumCleanup()
                if not self._chromium.collect(mw, report.finished):
                    report.finished()

        # sync_did_finish precedes Anki's reset. The one-shot waits for
        # progress dialogs and runs on the UI thread, like Anki's dialog GC.
        mw.progress.single_shot(1000, collect)
        return True
