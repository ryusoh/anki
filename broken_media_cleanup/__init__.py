"""Clean broken media after opening a profile or syncing, and on demand."""

from __future__ import annotations

import logging
from concurrent.futures import Future
from pathlib import Path
from threading import Event
from typing import Any

import aqt  # type: ignore
from anki import collection  # type: ignore
from aqt import gui_hooks, operations  # type: ignore
from aqt.utils import showText, tooltip  # type: ignore

from .cleanup import Scan, scan
from .notes import clean_collection

_CHECKPOINT = "broken_media_cleanup_v1"
_TITLE = "破損メディアの整理"
_RESTORE = "復元するには自動整理を無効にし、「ツール」→「メディアをチェック」を開いてください。"
logger = logging.getLogger(__name__)


def _config() -> dict[str, bool]:
    return aqt.mw.addonManager.getConfig(__name__) or {}


class Cleanup:
    def __init__(self) -> None:
        self.active = False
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
            self.last or "このセッションではまだ移動していません。",
            title=_TITLE,
            plain_text_edit=True,
        )

    def profile_opened(self) -> None:
        self.active = True
        self.request()

    def profile_closed(self) -> None:
        self._cancel()
        self.active = self.syncing = self.pending = self.manual = False
        self.last = ""

    def _cancel(self) -> None:
        if self.running is not None:
            self.running.set()
            self.running = None

    def sync_started(self) -> None:
        self.syncing = True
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
            self._cancel()
        elif self.pending:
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
                self.pending = self.manual = False
                return False
            return True

        def failed(error: Exception) -> None:
            if current():
                self.running = None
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

        def scanned(future: Future[Scan]) -> None:
            if not current():
                return
            try:
                files = future.result()
            except Exception as error:
                failed(error)
                return
            if not files.files:
                finished(files)
                return
            remove_refs = _config().get("remove_references", True) is True

            def commit(active: Any) -> Scan:
                if active is not col or stop.is_set():
                    return Scan(folder, files.cutoff, changes=collection.OpChanges())
                result = clean_collection(col, files, stop, remove_refs=remove_refs)
                if result.changes is None:
                    result.changes = collection.OpChanges()
                return result

            operation = operations.CollectionOp(parent=mw, op=commit)
            operation.success(finished).failure(failed).run_in_background()

        # Only the short write phase needs the collection executor and undo notifications.
        mw.taskman.run_in_background(
            lambda: scan(folder, stop, since=since), scanned, uses_collection=False
        )

    def _report(self, result: Scan) -> None:
        summary = f"破損メディア {len(result.files)} 件をゴミ箱に移動しました。"
        if result.notes:
            summary += (
                f"\nノート {result.notes} 件から参照を削除しました。「元に戻す」で復元できます。"
            )
        if result.skipped:
            summary += f"\n{result.skipped} 件をスキップしました。"
        report = summary
        if result.files:
            rows = [f"{name} （{reason}）" for name, (_, reason) in sorted(result.files.items())]
            report = "\n\n".join([summary, "\n".join(rows), _RESTORE])
        if result.files or result.skipped:
            self.last = report
        if self.manual:
            showText(report, title=_TITLE, plain_text_edit=True)
        elif result.files or result.skipped:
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
gui_hooks.webview_did_receive_js_message.append(coordinator.on_message)
