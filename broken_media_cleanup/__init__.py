"""Clean broken media after opening a profile or syncing, and on demand."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any

import aqt  # type: ignore
from anki import collection  # type: ignore
from aqt import gui_hooks, operations  # type: ignore
from aqt.utils import showText, tooltip, tr  # type: ignore

from .cleanup import Scan, move_to_trash, scan
from .duplicates import DuplicatePlan
from .missing_media import ReferenceScan, find_references
from .notes import clean_collection
from .unused_media import Unused, find_unused

_IDLE_MS = 3000
_UNUSED_BATCH = 32
_CHECKPOINT = "broken_media_cleanup_v1"
_TITLE = "破損メディアの整理"
_RESTORE = "復元するには自動整理を無効にし、「ツール」→「メディアをチェック」を開いてください。"
logger = logging.getLogger(__name__)


def _config() -> dict[str, bool]:
    return aqt.mw.addonManager.getConfig(__name__) or {}


def _enabled(*settings: str) -> bool:
    config = _config()
    return (
        config.get("automatic") is True
        and all(config.get(name, True) is True for name in settings)
        and aqt.mw.pm.media_syncing_enabled()
    )


@dataclass(frozen=True)
class Confirmation:
    col: Any
    synced_at: int
    paired: bool


@dataclass
class Inventory:
    refs: ReferenceScan = field(default_factory=ReferenceScan)
    unused: Unused | None = None


def _when_idle(mw: Any, stop: Event, run: Callable[[], None]) -> None:
    if stop.is_set():
        return
    # A reviewer or an editor may still hold a card or unsaved note fields.
    window = mw.app.activeWindow()
    if mw.state == "review" or (window is not None and window is not mw):
        mw.progress.single_shot(_IDLE_MS, lambda: _when_idle(mw, stop, run))
    else:
        run()


def _move_unused_batch(col: Any, files: Scan, unused: Unused, stop: Event) -> None:
    batch = Scan(files.folder, unused.cutoff)
    for _ in range(_UNUSED_BATCH):
        name, info = unused.files.popitem()
        if name not in files.files:
            batch.files[name] = info
    moved = move_to_trash(batch, col.media.trash_files, stop)
    files.unused.update(moved.files)
    files.skipped += moved.skipped


class Cleanup:
    def __init__(self) -> None:
        self.active = False
        self.media_collection: Any = None
        self.sync_collection: Any = None
        self.paired = False
        self.confirmed: Confirmation | None = None
        self.syncing = False
        self.pending = False
        self.manual = False
        self.running: Event | None = None
        self.last = ""
        self.cache: dict[bytes, set[bytes]] = {}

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
        self.sync_collection = self.media_collection = self.confirmed = None
        self.paired = False
        self.active = self.syncing = self.pending = self.manual = False
        self.last = ""
        self.cache = {}

    def _cancel(self) -> None:
        if self.running is not None:
            self.running.set()
            self.running = None

    def sync_started(self) -> None:
        self.syncing = True
        self.sync_collection = aqt.mw.col if self.active else None
        self.media_collection = self.confirmed = None
        self._cancel()

    def collection_closing(self, col: Any) -> None:
        # A full download can start the media monitor even after a failed transfer.
        self.sync_collection = self.media_collection = self.confirmed = None
        self._cancel()

    def sync_finished(self) -> None:
        self.syncing = False
        self.sync_collection = None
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
            # Normal sync starts the media monitor on success before sync_did_finish.
            self.paired = (
                self.sync_collection is not None and self.sync_collection is self.media_collection
            )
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
        paired = self.paired and not self.syncing
        if (
            entry == tr.sync_media_complete()
            and synced is mw.col
            and (
                _enabled("remove_references", "remove_missing_references")
                or (paired and _enabled("trash_unused_media"))
                or (paired and _enabled("remove_references", "deduplicate_media"))
                or (paired and _enabled("remove_references", "deduplicate_references"))
            )
        ):
            self.confirmed = Confirmation(synced, int(time.time()), paired)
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

        from .notes import _candidate_ids
        from .snapshot import SnapshotChanged, snapshot

        col = mw.col
        manual = self.manual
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
            if self.confirmed and self.confirmed.col is col:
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
            if not files.files and not confirmed:
                finished(files)
                return
            if manual:
                prepare(files, confirmed)
            else:
                # Give the user time to resume studying after Sync.
                mw.progress.single_shot(
                    _IDLE_MS, lambda: _when_idle(mw, stop, lambda: prepare(files, confirmed))
                )

        def prepare(files: Scan, confirmed: Confirmation | None, retries: int = 2) -> None:
            if not current():
                return
            synced_at = confirmed.synced_at if confirmed and confirmed.col is col else 0
            paired = bool(synced_at and confirmed and confirmed.paired)
            missing = bool(synced_at and _enabled("remove_references", "remove_missing_references"))
            unused = paired and _enabled("trash_unused_media")
            dedup = paired and _enabled("remove_references", "deduplicate_media")
            repeated = paired and _enabled("remove_references", "deduplicate_references")
            settings = _config().copy()
            damaged = bool(files.files and settings.get("remove_references", True) is True)
            cache = self.cache.copy()

            def retry(error: Exception) -> None:
                if not current():
                    return
                if isinstance(error, SnapshotChanged) and retries:

                    def again() -> None:
                        prepare(files, confirmed, retries - 1)

                    mw.progress.single_shot(_IDLE_MS, lambda: _when_idle(mw, stop, again))
                else:
                    failed(error)

            def capture() -> tuple[str, int, list[dict]]:
                if stop.is_set() or mw.col is not col:
                    raise SnapshotChanged
                mod = col.mod
                models = deepcopy(col.models.all()) if unused or dedup else []
                return col.path, mod, models

            def captured(done: Future[tuple[str, int, list[dict]]]) -> None:
                if not current():
                    return
                try:
                    path, mod, models = done.result()
                except Exception as error:
                    retry(error)
                    return

                def discover() -> tuple[Inventory, set[int]]:
                    inventory = Inventory()
                    with snapshot(path, mod, models, stop) as view:
                        if missing or repeated:
                            inventory.refs = find_references(
                                view,
                                folder,
                                stop,
                                synced_at=synced_at,
                                check_missing=missing,
                                check_repeated=repeated,
                                cache=cache,
                            )
                        if unused or dedup:
                            inventory.unused = find_unused(
                                view, folder, stop, synced_at=synced_at, deduplicate=dedup
                            )
                        ids = _candidate_ids(view, files, stop) if damaged else set()
                    return inventory, ids

                def discovered(result: Future[tuple[Inventory, set[int]]]) -> None:
                    if not current():
                        return
                    try:
                        inventory, ids = result.result()
                    except Exception as error:
                        retry(error)
                        return
                    self.cache = cache

                    def write() -> None:
                        if not current():
                            return
                        if settings != _config():
                            retry(SnapshotChanged())
                            return
                        apply(files, inventory, synced_at, ids, mod, retry)

                    if manual:
                        write()
                    else:
                        _when_idle(mw, stop, write)

                mw.taskman.run_in_background(discover, discovered, uses_collection=False)

            if damaged or missing or repeated or unused or dedup:
                mw.taskman.run_in_background(capture, captured)
            else:
                apply(files, Inventory(), 0, set(), None, retry)

        def apply(
            files: Scan,
            inventory: Inventory,
            synced_at: int,
            ids: set[int],
            mod: int | None,
            retry: Callable[[Exception], None],
        ) -> None:
            unused = inventory.unused
            if not _enabled("remove_references", "remove_missing_references"):
                inventory.refs.missing.clear()
            if not _enabled("remove_references", "deduplicate_references"):
                inventory.refs.repeated = None
            if unused:
                if not _enabled("trash_unused_media"):
                    unused.files.clear()
                if not _enabled("remove_references", "deduplicate_media"):
                    unused.duplicate_plan = DuplicatePlan()
            if (
                not files.files
                and not inventory.refs.missing
                and not inventory.refs.repeated
                and not (unused and (unused.files or unused.duplicate_plan.redirects))
            ):
                if unused:
                    files.skipped += unused.skipped
                finished(files)
                return
            config = _config().copy()
            media_enabled = mw.pm.media_syncing_enabled()
            remove_refs = config.get("remove_references", True) is True
            tag_empty_notes = config.get("tag_empty_notes", True) is True

            def commit(active: Any) -> Scan | None:
                if active is not col or stop.is_set():
                    return Scan(folder, files.cutoff, changes=collection.OpChanges())
                if not manual and mw.state == "review":
                    return None
                if (
                    (mod is not None and active.mod != mod)
                    or config != _config()
                    or (synced_at and media_enabled != mw.pm.media_syncing_enabled())
                ):
                    raise SnapshotChanged
                if not manual and unused and len(unused.files) > _UNUSED_BATCH:
                    _move_unused_batch(active, files, unused, stop)
                    return None
                result = clean_collection(
                    col,
                    files,
                    stop,
                    remove_refs=remove_refs,
                    tag_empty_notes=tag_empty_notes,
                    missing=inventory.refs.missing,
                    repeated=inventory.refs.repeated,
                    synced_at=synced_at,
                    unused=unused,
                    damaged_ids=ids,
                )
                result.unused.update(files.unused)
                if result.changes is None:
                    result.changes = collection.OpChanges()
                return result

            if manual:
                operation = operations.CollectionOp(parent=mw, op=commit)
                operation.success(finished).failure(retry).run_in_background()
                return

            def submit() -> None:
                if current():
                    operation = operations.QueryOp(parent=mw, op=commit, success=saved)
                    operation.failure(retry).run_in_background()

            def saved(result: Scan | None) -> None:
                if result is None:
                    # Leave room for deck selection and grading before another batch.
                    mw.progress.single_shot(50, lambda: _when_idle(mw, stop, submit))
                    return
                try:
                    finished(result)
                finally:
                    if mw.col is col:
                        operations.on_op_finished(mw, result, None)

            # QueryOp serializes the write without starting the application-modal
            # progress timer. Notify the same undo and UI hooks as CollectionOp.
            submit()

        mw.taskman.run_in_background(
            lambda: scan(folder, stop, since=since), scanned, uses_collection=False
        )

    def _report(self, result: Scan) -> None:
        summary = f"破損メディア {len(result.files)} 件をゴミ箱に移動しました。"
        if result.unused:
            summary += f"\n未使用メディア {len(result.unused)} 件をゴミ箱に移動しました。"
        if result.duplicates:
            summary += f"\n重複メディア {len(result.duplicates)} 件をゴミ箱に移動しました。"
        if result.repeated:
            summary += f"\nフィールド内で重複した参照 {result.repeated} 件を削除しました。"
        if result.missing:
            summary += f"\n見つからないファイル {len(result.missing)} 件の参照を整理しました。"
        if result.notes:
            summary += f"\nノート {result.notes} 件のメディア参照を更新しました。「元に戻す」で復元できます。"
        if result.tagged:
            summary += f"\n空になったノート {result.tagged} 件に「cf」タグを付けました。"
        if result.skipped:
            summary += f"\n{result.skipped} 件をスキップしました。"
        report = summary
        if result.files or result.unused or result.missing or result.duplicates:
            rows = [f"{name} （{reason}）" for name, (_, reason) in sorted(result.files.items())]
            rows.extend(f"{name} （未使用）" for name in sorted(result.unused))
            rows.extend(
                f"{old} → {keep} （重複）" for old, keep in sorted(result.duplicates.items())
            )
            rows.extend(f"{name} （同期後も見つからず）" for name in sorted(result.missing))
            report = "\n\n".join([summary, "\n".join(rows)])
            if result.files or result.unused or result.duplicates:
                report += "\n\n" + _RESTORE
        changed = result.files or result.unused or result.missing or result.notes or result.skipped
        if changed:
            self.last = report
        if self.manual:
            showText(report, title=_TITLE, plain_text_edit=True)
        elif changed:
            tooltip(
                summary.replace("\n", "<br>") + f"<br>ツール → {_TITLE} → 前回の整理結果",
                period=6000,
            )


coordinator = Cleanup()
gui_hooks.main_window_did_init.append(coordinator.setup_menu)
gui_hooks.profile_did_open.append(coordinator.profile_opened)
gui_hooks.profile_will_close.append(coordinator.profile_closed)
gui_hooks.collection_will_temporarily_close.append(coordinator.collection_closing)
gui_hooks.sync_will_start.append(coordinator.sync_started)
gui_hooks.sync_did_finish.append(coordinator.sync_finished)
gui_hooks.media_sync_did_start_or_stop.append(coordinator.media_sync_changed)
gui_hooks.media_sync_did_progress.append(coordinator.media_progress)
gui_hooks.webview_did_receive_js_message.append(coordinator.on_message)
