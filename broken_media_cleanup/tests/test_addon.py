from __future__ import annotations

import os
import time
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import broken_media_cleanup as addon
from broken_media_cleanup.cleanup import scan


@pytest.fixture
def app(monkeypatch, tmp_path):
    mw = Mock()
    folder = tmp_path / "collection.media"
    folder.mkdir()
    trash = tmp_path / "media.trash"
    trash.mkdir()
    mw.col.media.dir.return_value = str(folder)
    mw.col.db.list.return_value = []
    mw.col.media.trash_files.side_effect = lambda names: (folder / names[0]).rename(
        trash / names[0]
    )
    mw.pm.profile = {}
    mw.media_syncer.is_syncing.return_value = False
    mw.addonManager.getConfig.return_value = {"automatic": True}
    monkeypatch.setattr(addon, "aqt", SimpleNamespace(mw=mw))
    monkeypatch.setattr(addon, "tooltip", Mock())
    monkeypatch.setattr(addon, "showText", Mock())
    monkeypatch.setattr(
        addon,
        "scan",
        lambda folder, stop, since: scan(folder, stop, since=since, cutoff=time.time() + 5),
    )
    (folder / "bad.mp3").touch()
    queue = []
    mw.progress.single_shot.side_effect = lambda delay, callback: queue.append(callback)

    def submit(task, done, uses_collection=True):
        def run():
            future = Future()
            try:
                future.set_result(task())
            except Exception as exc:
                future.set_exception(exc)
            done(future)

        queue.append(run)

    mw.taskman.run_in_background.side_effect = submit

    def collection_op(*, parent, op):
        operation = Mock()
        operation.success.return_value = operation.failure.return_value = operation

        def complete(future):
            if future.exception():
                operation.failure.call_args.args[0](future.exception())
            else:
                operation.success.call_args.args[0](future.result())

        operation.run_in_background.side_effect = lambda: parent.taskman.run_in_background(
            lambda: op(parent.col), complete
        )
        return operation

    monkeypatch.setattr(addon, "operations", SimpleNamespace(CollectionOp=collection_op))

    def drain():
        while queue:
            queue.pop(0)()

    return addon.Cleanup(), mw, queue, drain


def test_startup_waits_for_both_syncs_and_runs_once(app):
    cleanup, mw, queue, drain = app
    cleanup.profile_opened()
    cleanup.sync_started()
    drain()
    mw.taskman.run_in_background.assert_not_called()
    mw.media_syncer.is_syncing.return_value = True
    cleanup.sync_finished()
    drain()
    mw.taskman.run_in_background.assert_not_called()
    mw.media_syncer.is_syncing.return_value = False
    cleanup.media_sync_changed(False)
    drain()
    mw.col.media.trash_files.assert_called_once_with(["bad.mp3"])
    assert mw.taskman.run_in_background.call_args_list[0].kwargs["uses_collection"] is False
    assert mw.taskman.run_in_background.call_args_list[1].kwargs.get("uses_collection", True)
    assert "1" in addon.tooltip.call_args.args[0]
    assert "bad.mp3" not in str(mw.pm.profile)
    assert mw.pm.profile


def test_each_toolbar_sync_checks_new_files_without_rechecking_old_ones(app, tmp_path):
    cleanup, mw, _, drain = app
    cleanup.profile_opened()
    drain()
    mw.col.media.trash_files.assert_called_once()
    mw.col.media.trash_files.reset_mock()
    (tmp_path / "media.trash" / "bad.mp3").rename(tmp_path / "collection.media" / "bad.mp3")
    cleanup.sync_started()
    cleanup.sync_finished()
    drain()
    assert mw.taskman.run_in_background.call_count == 3
    mw.col.media.trash_files.assert_not_called()
    cleanup.show_last()
    assert "bad.mp3" in addon.showText.call_args.args[0]
    cleanup.profile_closed()
    cleanup.sync_started()
    cleanup.sync_finished()
    drain()
    assert mw.taskman.run_in_background.call_count == 3


@pytest.mark.parametrize("interrupt", ["profile", "sync", "media", "disable"])
def test_cancel_after_scan_before_trash(app, interrupt):
    cleanup, mw, queue, drain = app
    cleanup.profile_opened()
    queue.pop(0)()
    queue.pop(0)()
    assert len(queue) == 1
    if interrupt == "profile":
        cleanup.profile_closed()
    elif interrupt == "sync":
        cleanup.sync_started()
    elif interrupt == "media":
        mw.media_syncer.is_syncing.return_value = True
        cleanup.media_sync_changed(True)
    else:
        cleanup.profile_closed()
        mw.addonManager.getConfig.return_value = {"automatic": False}
        cleanup.profile_opened()
    drain()
    mw.col.media.trash_files.assert_not_called()
    assert not mw.pm.profile


def test_manual_run_ignores_auto_setting_and_reports_names_as_plain_text(app):
    cleanup, mw, _, drain = app
    mw.addonManager.getConfig.return_value = {"automatic": False}
    cleanup.profile_opened()
    cleanup.sync_finished()
    drain()
    mw.taskman.run_in_background.assert_not_called()
    cleanup.setup_menu()
    menu = mw.form.menuTools.addMenu.return_value
    menu.addAction.return_value.triggered.connect.call_args_list[0].args[0](False)
    drain()
    mw.col.media.trash_files.assert_called_once_with(["bad.mp3"])
    assert "bad.mp3" in addon.showText.call_args.args[0]
    assert addon.showText.call_args.kwargs["plain_text_edit"]


def test_collection_switch_during_scan_discards_results(app):
    cleanup, mw, queue, drain = app
    cleanup.profile_opened()
    queue.pop(0)()
    old = mw.col
    mw.col = Mock()
    drain()
    old.media.trash_files.assert_not_called()
    mw.col.media.trash_files.assert_not_called()
    assert not mw.pm.profile


def test_worker_error_does_not_advance_checkpoint_or_prevent_retry(app, monkeypatch):
    cleanup, mw, _, drain = app
    with monkeypatch.context() as patch:
        patch.setattr(addon, "scan", Mock(side_effect=PermissionError))
        cleanup.profile_opened()
        drain()
    assert not mw.pm.profile
    addon.tooltip.assert_called_once()
    cleanup.sync_finished()
    drain()
    mw.col.media.trash_files.assert_called_once()


def test_hooks_registered():
    for hook, method in [
        ("main_window_did_init", "setup_menu"),
        ("profile_did_open", "profile_opened"),
        ("profile_will_close", "profile_closed"),
        ("sync_will_start", "sync_started"),
        ("sync_did_finish", "sync_finished"),
        ("media_sync_did_start_or_stop", "media_sync_changed"),
        ("webview_did_receive_js_message", "on_message"),
    ]:
        getattr(addon.gui_hooks, hook).append.assert_any_call(getattr(addon.coordinator, method))


def test_toolbar_click_during_media_sync_waits_even_when_anki_only_opens_log(app):
    cleanup, mw, _, drain = app
    cleanup.profile_opened()
    drain()
    mw.taskman.run_in_background.reset_mock()
    handled = (False, None)
    assert cleanup.on_message(handled, "sync", Mock()) is handled
    assert cleanup.on_message((True, 1), "sync", mw) == (True, 1)
    assert cleanup.on_message(handled, "decks", mw) is handled
    drain()
    mw.taskman.run_in_background.assert_not_called()

    mw.media_syncer.is_syncing.return_value = True
    assert cleanup.on_message(handled, "sync", mw) is handled
    drain()
    mw.taskman.run_in_background.assert_not_called()
    mw.media_syncer.is_syncing.return_value = False
    cleanup.media_sync_changed(False)
    drain()
    mw.taskman.run_in_background.assert_called_once()


def test_sync_discovers_a_newly_eligible_file(app, tmp_path):
    cleanup, mw, _, drain = app
    cleanup.profile_opened()
    drain()
    mw.col.media.trash_files.reset_mock()
    previous = time.time()
    mw.pm.profile[addon._CHECKPOINT] = previous + 1
    fresh = tmp_path / "collection.media" / "new.wav"
    fresh.touch()
    os.utime(fresh, (previous + 2, previous + 2))
    cleanup.on_message((False, None), "sync", mw)
    cleanup.sync_started()
    cleanup.sync_finished()
    drain()
    mw.col.media.trash_files.assert_called_once_with(["new.wav"])


def test_new_profile_has_no_report_from_old_profile(app):
    cleanup, mw, _, drain = app
    cleanup.profile_opened()
    drain()
    cleanup.profile_closed()
    cleanup.profile_opened()
    cleanup.show_last()
    assert "bad.mp3" not in addon.showText.call_args.args[0]


def test_skipped_file_report_and_periodic_sync_do_not_hide_failures(app):
    cleanup, mw, _, drain = app
    mw.col.media.trash_files.side_effect = PermissionError
    cleanup.profile_opened()
    drain()
    assert not mw.pm.profile
    cleanup.show_last()
    assert "1 件をスキップ" in addon.showText.call_args.args[0]
    cleanup.media_sync_changed(True)
    cleanup.media_sync_changed(False)
    drain()
    mw.col.media.trash_files.assert_called_once()


def test_default_profile_cleanup_saves_notes_and_explains_undo(app):
    cleanup, mw, _, drain = app
    mw.col.db.list.return_value = [1]
    note = mw.col.get_note.return_value
    note.fields = ["question", "answer [sound:bad.mp3]"]
    cleanup.profile_opened()
    drain()
    mw.col.update_notes.assert_called_once_with([note])
    assert note.fields == ["question", "answer "]
    cleanup.show_last()
    text = addon.showText.call_args.args[0]
    assert "ノート 1 件" in text
    assert "元に戻す" in text


def test_reference_cleanup_can_be_switched_off_separately(app):
    cleanup, mw, _, drain = app
    mw.addonManager.getConfig.return_value = {"automatic": True, "remove_references": False}
    cleanup.profile_opened()
    drain()
    mw.col.media.trash_files.assert_called_once_with(["bad.mp3"])
    mw.col.db.list.assert_not_called()
