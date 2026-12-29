"""Clean broken media after opening a profile or syncing, and on demand."""

from __future__ import annotations

import logging
import time
from concurrent.futures import Future
from pathlib import Path
from threading import Event
from typing import Any

import aqt  # type: ignore
from anki import collection  # type: ignore
from aqt import gui_hooks, operations  # type: ignore
from aqt.utils import showText, tooltip, tr  # type: ignore

from .cleanup import Scan, scan
from .missing_media import find_missing
from .notes import clean_collection

_CHECKPOINT = "broken_media_cleanup_v1"
_TITLE = "破損メディアの整理"
_RESTORE = "復元するには自動整理を無効にし、「ツール」→「メディアをチェック」を開いてください。"
logger = logging.getLogger(__name__)


def _config() -> dict[str, bool]:
    return aqt.mw.addonManager.getConfig(__name__) or {}


def _missing_enabled() -> bool:
    config = _config()
    return (
        config.get("automatic") is True
        and config.get("remove_references", True) is True
        and config.get("remove_missing_references", True) is True
        and aqt.mw.pm.media_syncing_enabled()
    )


class Cleanup:
    def __init__(self) -> None:
        self.active = False
        self.media_collection: Any = None
        self.confirmed: tuple[Any, int] | None = None
        self.syncing = False
        self.pending = False
        self.manual = False
        self.running: Event | None = None
        self.last = ""

    def setup_menu(self) -> None:
        menu = aqt.mw.form.menuTools.addMenu(_TITLE)
        menu.addAction("今すぐ整理").triggered.connect(lambda _: self.request(manual=True))
        menu.addAction("前回の整理結果").triggered.connect(lambda _: self.show_last())

    def show_last(self) -> None:
        showText(
            self.last or "このセッションではまだ整理結果がありません。",
            title=_TITLE,
            plain_text_edit=True,
        )

    def profile_opened(self) -> None:
        self.active = True
        self.request()

    def profile_closed(self) -> None:
        self._cancel()
        self.media_collection = self.confirmed = None
        self.active = self.syncing = self.pending = self.manual = False
        self.last = ""

    def _cancel(self) -> None:
        if self.running is not None:
            self.running.set()
            self.running = None

    def sync_started(self) -> None:
        self.syncing = True
        self.media_collection = self.confirmed = None
        self._cancel()

    def sync_finished(self) -> None:
        self.syncing = False
        self.request()

    def on_message(self, handled: tuple[bool, Any], message: str, context: Any) -> tuple[bool, Any]:
        # During media sync the toolbar opens the log without starting another sync.
        if self.active and not handled[0] and message == "sync":
            if getattr(context, "toolbar", None) is aqt.mw.toolbar:
                self.request()
        return handled

    def media_sync_changed(self, running: bool) -> None:
        if running:
            self.confirmed = None
            self.media_collection = aqt.mw.col if self.active else None
            self._cancel()
        elif self.pending:
            self.request()

    def media_progress(self, entry: str) -> None:
        # Anki posts the stop hook before inspecting the sync future for errors.
        # Only the success path posts this localized completion message.
        mw = aqt.mw
        if self.media_collection is None or mw.media_syncer.is_syncing():
            return
        synced = self.media_collection
        self.media_collection = None
        if entry == tr.sync_media_complete() and synced is mw.col and _missing_enabled():
            self.confirmed = (synced, int(time.time()))
            self.request()

    def request(self, *, manual: bool = False) -> None:
        if not self.active:
            return
        if manual:
            self._cancel()
            self.manual = True
            tooltip("破損メディアを確認します。同期中の場合は完了後に開始します。")
        self.pending = True
        # Anki starts its optional startup sync immediately after profile_did_open.
        aqt.mw.progress.single_shot(0, self._start)

    def _start(self) -> None:
        mw = aqt.mw
        if not self.pending or self.running or self.syncing or mw.col is None:
            return
        if mw.media_syncer.is_syncing():
            return
        if not self.manual and _config().get("automatic") is not True:
            self.confirmed = None
            self.pending = False
            return

        col = mw.col
        folder = Path(col.media.dir())
        since = 0 if self.manual else mw.pm.profile.get(_CHECKPOINT, 0)
        stop = self.running = Event()

        def current() -> bool:
            if stop.is_set():
                return False
            if mw.col is not col or (not self.manual and _config().get("automatic") is not True):
                self._cancel()
                self.confirmed = None
                self.pending = self.manual = False
                return False
            return True

        def failed(error: Exception) -> None:
            if current():
                self.running = None
                self.confirmed = None
                self.pending = self.manual = False
                logger.error("Media cleanup failed", exc_info=error)
                tooltip("破損メディアの整理を完了できませんでした。ゴミ箱を確認してください。")

        def finished(result: Scan) -> None:
            if not current():
                return
            self.running = None
            self.pending = False
            if not result.skipped:
                mw.pm.profile[_CHECKPOINT] = result.cutoff
            self._report(result)
            self.manual = False
            if self.confirmed and self.confirmed[0] is col:
                self.request()

        def scanned(future: Future[Scan]) -> None:
            if not current():
                return
            try:
                files = future.result()
            except Exception as error:
                failed(error)
                return
            confirmed = self.confirmed
            self.confirmed = None
            if confirmed and confirmed[0] is col and _missing_enabled():
                synced_at = confirmed[1]

                def discovered(done: Future[dict[int, set[str]]]) -> None:
                    if not current():
                        return
                    try:
                        missing = done.result()
                    except Exception as error:
                        failed(error)
                        return
                    apply(files, missing if _missing_enabled() else {}, synced_at)

                mw.taskman.run_in_background(
                    lambda: find_missing(col, folder, stop, synced_at=synced_at), discovered
                )
            else:
                apply(files, {}, 0)

        def apply(files: Scan, missing: dict[int, set[str]], synced_at: int) -> None:
            if not files.files and not missing:
                finished(files)
                return
            remove_refs = _config().get("remove_references", True) is True

            def commit(active: Any) -> Scan:
                if active is not col or stop.is_set():
                    return Scan(folder, files.cutoff, changes=collection.OpChanges())
                result = clean_collection(
                    col, files, stop, remove_refs=remove_refs, missing=missing, synced_at=synced_at
                )
                if result.changes is None:
                    result.changes = collection.OpChanges()
                return result

            operation = operations.CollectionOp(parent=mw, op=commit)
            operation.success(finished).failure(failed).run_in_background()

        # The file scan runs separately from serialized note reads and undoable updates.
        mw.taskman.run_in_background(
            lambda: scan(folder, stop, since=since), scanned, uses_collection=False
        )

    def _report(self, result: Scan) -> None:
        summary = f"破損メディア {len(result.files)} 件をゴミ箱に移動しました。"
        if result.missing:
            summary += f"\n見つからないファイル {len(result.missing)} 件の参照を整理しました。"
        if result.notes:
            summary += (
                f"\nノート {result.notes} 件から参照を削除しました。「元に戻す」で復元できます。"
            )
        if result.skipped:
            summary += f"\n{result.skipped} 件をスキップしました。"
        report = summary
        if result.files or result.missing:
            rows = [f"{name} （{reason}）" for name, (_, reason) in sorted(result.files.items())]
            rows.extend(f"{name} （同期後も見つからず）" for name in sorted(result.missing))
            report = "\n\n".join([summary, "\n".join(rows)])
            if result.files:
                report += "\n\n" + _RESTORE
        if result.files or result.missing or result.skipped:
            self.last = report
        if self.manual:
            showText(report, title=_TITLE, plain_text_edit=True)
        elif result.files or result.missing or result.skipped:
            tooltip(
                summary.replace("\n", "<br>") + f"<br>ツール → {_TITLE} → 前回の整理結果",
                period=6000,
            )


coordinator = Cleanup()
gui_hooks.main_window_did_init.append(coordinator.setup_menu)
gui_hooks.profile_did_open.append(coordinator.profile_opened)
gui_hooks.profile_will_close.append(coordinator.profile_closed)
gui_hooks.sync_will_start.append(coordinator.sync_started)
gui_hooks.sync_did_finish.append(coordinator.sync_finished)
gui_hooks.media_sync_did_start_or_stop.append(coordinator.media_sync_changed)
gui_hooks.media_sync_did_progress.append(coordinator.media_progress)
gui_hooks.webview_did_receive_js_message.append(coordinator.on_message)
