from __future__ import annotations

import os
import time
from concurrent.futures import Future
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import broken_media_cleanup as addon
from broken_media_cleanup.cleanup import scan


@pytest.fixture
def app(monkeypatch, tmp_path):
    mw = Mock()
    mw.state = "deckBrowser"
    mw.app.activeWindow.return_value = None
    mw.col.models.all.return_value = []
    mw.col.mod = 100
    mw.col.path = str(tmp_path / "collection.anki2")

    def snapshot(path, mod, models, stop):
        assert path == mw.col.path
        return nullcontext(
            SimpleNamespace(mod=mod, models=SimpleNamespace(all=lambda: models), db=mw.col.db)
        )

    monkeypatch.setattr("broken_media_cleanup.snapshot.snapshot", snapshot)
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

    monkeypatch.setattr(
        addon,
        "operations",
        SimpleNamespace(
            CollectionOp=Mock(side_effect=collection_op),
            QueryOp=Mock(
                side_effect=lambda parent, op, success: collection_op(parent=parent, op=op).success(
                    success
                )
            ),
            on_op_finished=Mock(),
        ),
    )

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
    assert mw.taskman.run_in_background.call_count == 5
    mw.col.media.trash_files.assert_not_called()
    cleanup.show_last()
    assert "bad.mp3" in addon.showText.call_args.args[0]
    cleanup.profile_closed()
    cleanup.sync_started()
    cleanup.sync_finished()
    drain()
    assert mw.taskman.run_in_background.call_count == 5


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
        ("collection_will_temporarily_close", "collection_closing"),
        ("sync_will_start", "sync_started"),
        ("sync_did_finish", "sync_finished"),
        ("media_sync_did_start_or_stop", "media_sync_changed"),
        ("media_sync_did_progress", "media_progress"),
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


@pytest.mark.parametrize("enabled", [True, False])
def test_automatic_cleanup_can_tag_and_report_empty_notes_separately(app, enabled):
    cleanup, mw, _, drain = app
    if not enabled:
        mw.addonManager.getConfig.return_value["tag_empty_notes"] = False
    mw.col.db.list.return_value = [1]
    note = mw.col.get_note.return_value
    note.fields = ["[sound:bad.mp3]", "<br>"]
    note.tags = ["study"]
    cleanup.profile_opened()
    drain()
    mw.col.update_notes.assert_called_once_with([note])
    assert note.fields == ["", "<br>"]
    assert note.tags == (["study", "cf"] if enabled else ["study"])
    cleanup.show_last()
    for message in (addon.tooltip.call_args.args[0], addon.showText.call_args.args[0]):
        assert ("空になったノート 1 件に「cf」" in message) == enabled


def test_reference_cleanup_can_be_switched_off_separately(app):
    cleanup, mw, _, drain = app
    mw.addonManager.getConfig.return_value = {"automatic": True, "remove_references": False}
    cleanup.profile_opened()
    drain()
    mw.col.media.trash_files.assert_called_once_with(["bad.mp3"])
    mw.col.db.list.assert_not_called()


@pytest.fixture
def syncing(app, monkeypatch):
    cleanup, mw, queue, drain = app
    monkeypatch.setattr(
        addon, "tr", SimpleNamespace(sync_media_complete=lambda: "同期が完了しました")
    )
    mw.pm.media_syncing_enabled.return_value = True
    mw.col.db.all.return_value = [(91, "question\x1fanswer [sound:absent.mp3]")]
    mw.col.get_note.return_value.mod = 0
    mw.col.get_note.return_value.fields = ["question", "answer [sound:absent.mp3]"]
    cleanup.profile_opened()
    drain()
    mw.col.db.all.assert_not_called()
    return app


def finish_media(cleanup, mw):
    mw.media_syncer.is_syncing.return_value = True
    cleanup.media_sync_changed(True)
    mw.media_syncer.is_syncing.return_value = False
    cleanup.media_sync_changed(False)


def test_only_successful_media_sync_removes_missing_refs_without_new_damage(syncing):
    cleanup, mw, _, drain = syncing
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.update_notes.assert_called_once()
    assert mw.col.get_note.return_value.fields == ["question", "answer "]
    cleanup.show_last()
    report = addon.showText.call_args.args[0]
    assert "absent.mp3" in report
    assert "元に戻す" in report
    assert "absent.mp3" not in str(mw.pm.profile)
    cleanup.media_progress("同期が完了しました")
    cleanup.request(manual=True)
    drain()
    mw.col.db.all.assert_called_once()


@pytest.mark.parametrize(
    "case", ["failed", "aborted", "disabled", "no_start", "closed", "off", "refs_off"]
)
def test_no_missing_cleanup_on_unsuccessful_or_disabled_sync(syncing, case):
    cleanup, mw, _, drain = syncing
    cleanup.sync_started()
    if case != "no_start":
        finish_media(cleanup, mw)
    if case == "disabled":
        mw.pm.media_syncing_enabled.return_value = False
    elif case == "closed":
        cleanup.profile_closed()
        cleanup.profile_opened()
    elif case == "off":
        mw.addonManager.getConfig.return_value = {
            "automatic": True,
            "remove_missing_references": False,
        }
    elif case == "refs_off":
        mw.addonManager.getConfig.return_value = {"automatic": True, "remove_references": False}
    cleanup.sync_finished()
    if case != "failed":
        cleanup.media_progress("中止" if case == "aborted" else "同期が完了しました")
    drain()
    mw.col.db.all.assert_not_called()
    mw.col.update_notes.assert_not_called()


def test_success_after_periodic_media_sync_also_runs_without_toolbar_click(syncing):
    cleanup, mw, _, drain = syncing
    finish_media(cleanup, mw)
    drain()
    mw.col.db.all.assert_not_called()
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.update_notes.assert_called_once()


def test_manual_cleanup_during_sync_respects_disabled_automatic_cleanup(syncing):
    cleanup, mw, _, drain = syncing
    mw.addonManager.getConfig.return_value = {"automatic": False}
    cleanup.sync_started()
    cleanup.request(manual=True)
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    drain()
    addon.showText.assert_called_once()
    mw.col.db.all.assert_not_called()
    mw.col.update_notes.assert_not_called()


def test_new_sync_cancels_queued_missing_note_changes(syncing):
    cleanup, mw, queue, drain = syncing
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    while queue and not mw.col.db.all.called:
        queue.pop(0)()
    assert mw.col.db.all.called and queue
    cleanup.sync_started()
    drain()
    mw.col.update_notes.assert_not_called()


def test_leave_notes_edited_after_discovery_for_the_next_sync(syncing):
    cleanup, mw, queue, drain = syncing
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    while queue and not mw.col.db.all.called:
        queue.pop(0)()
    assert mw.col.db.all.called and queue
    mw.col.get_note.return_value.mod = int(time.time()) + 1
    drain()
    mw.col.update_notes.assert_not_called()


def test_disabling_media_sync_during_discovery_preserves_notes(syncing):
    cleanup, mw, queue, drain = syncing
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    queue.pop(0)()
    queue.pop(0)()
    mw.pm.media_syncing_enabled.return_value = False
    drain()
    mw.col.update_notes.assert_not_called()


def test_failed_inventory_leaves_notes_intact_and_allows_retry(syncing):
    cleanup, mw, _, drain = syncing
    mw.col.db.all.side_effect = RuntimeError("read failed")
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.update_notes.assert_not_called()
    mw.col.db.all.side_effect = None
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.update_notes.assert_called_once()


@pytest.fixture
def unused(syncing, monkeypatch):
    cleanup, mw, queue, drain = syncing
    mw.col.media.trash_files.reset_mock()
    mw.col.db.all.return_value = [(91, "word\x1f[sound:used.mp3]")]
    mw.col.models.all.return_value = [{"css": "", "tmpls": []}]
    mw.col.mod = 123
    folder = addon.Path(mw.col.media.dir())
    (folder / "used.mp3").write_bytes(b"recording")
    (folder / "orphan.jpg").write_bytes(b"image")
    now = int(time.time()) + 86500
    monkeypatch.setattr(addon, "time", SimpleNamespace(time=lambda: now))
    return cleanup, mw, queue, drain


def test_unused_moves_only_after_both_syncs_and_is_reported(unused):
    cleanup, mw, _, drain = unused
    cleanup.request(manual=True)
    drain()
    mw.col.media.trash_files.assert_not_called()
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    drain()
    mw.col.media.trash_files.assert_not_called()
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.media.trash_files.assert_called_once_with(["orphan.jpg"])
    mw.col.update_notes.assert_not_called()
    cleanup.show_last()
    report = addon.showText.call_args.args[0]
    assert "未使用" in report and "orphan.jpg" in report and "復元" in report


@pytest.mark.parametrize("case", ["periodic", "failed", "aborted", "off", "new_sync", "full"])
def test_no_unused_cleanup_without_confirmed_paired_sync(unused, case):
    cleanup, mw, _, drain = unused
    if case != "periodic":
        cleanup.sync_started()
    if case == "full":
        cleanup.collection_closing(mw.col)
    finish_media(cleanup, mw)
    if case != "periodic":
        cleanup.sync_finished()
    if case == "off":
        mw.addonManager.getConfig.return_value = {"automatic": True, "trash_unused_media": False}
    if case == "new_sync":
        cleanup.sync_started()
        cleanup.sync_finished()
    if case != "failed":
        cleanup.media_progress("中止" if case == "aborted" else "同期が完了しました")
    drain()
    mw.col.media.trash_files.assert_not_called()


def test_unused_cleanup_independent_of_note_edit_preferences(unused):
    cleanup, mw, _, drain = unused
    mw.addonManager.getConfig.return_value = {"automatic": True, "remove_references": False}
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    drain()
    mw.col.media.trash_files.assert_called_once_with(["orphan.jpg"])
    mw.col.update_notes.assert_not_called()


def test_edit_between_discovery_and_trash_invalidates_unused_list(unused):
    cleanup, mw, queue, drain = unused
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    while queue and not mw.col.db.all.called:
        queue.pop(0)()
    assert mw.col.db.all.called and queue
    mw.col.mod += 1
    mw.col.db.all.return_value = [(91, '<img src="orphan.jpg">[sound:used.mp3]')]
    drain()
    mw.col.media.trash_files.assert_not_called()


def test_media_completed_before_note_sync_cannot_authorize_unused_cleanup(unused):
    cleanup, mw, _, drain = unused
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    cleanup.sync_finished()
    drain()
    mw.col.media.trash_files.assert_not_called()


@pytest.mark.parametrize("change", ["replace", "trash_collision", "profile_closed", "sync_started"])
def test_revalidate_unused_candidates_before_trashing(unused, change):
    cleanup, mw, queue, drain = unused
    cleanup.sync_started()
    mw.media_syncer.is_syncing.return_value = True
    cleanup.media_sync_changed(True)
    cleanup.sync_finished()
    mw.media_syncer.is_syncing.return_value = False
    cleanup.media_sync_changed(False)
    cleanup.media_progress("同期が完了しました")
    while queue and not mw.col.db.all.called:
        queue.pop(0)()
    assert mw.col.db.all.called and queue
    folder = addon.Path(mw.col.media.dir())
    if change == "replace":
        (folder / "orphan.jpg").write_bytes(b"new content")
    elif change == "trash_collision":
        (folder.parent / "media.trash" / "orphan.jpg").write_bytes(b"previous file")
    elif change == "profile_closed":
        cleanup.profile_closed()
    else:
        cleanup.sync_started()
    drain()
    mw.col.media.trash_files.assert_not_called()
    assert (folder / "orphan.jpg").exists()


@pytest.mark.parametrize(
    "case", ["paired", "periodic", "failed", "off", "edits_off", "interrupted"]
)
def test_duplicates_need_paired_success_and_permission_to_edit_notes(unused, case):
    import sqlite3
    from contextlib import closing

    cleanup, mw, queue, drain = unused
    config = {"automatic": True, "trash_unused_media": False, "remove_missing_references": False}
    if case == "off":
        config["deduplicate_media"] = False
    if case == "edits_off":
        config["remove_references"] = False
    mw.addonManager.getConfig.return_value = config
    folder = addon.Path(mw.col.media.dir())
    (folder / "a.mp3").write_bytes(b"recording")
    with closing(sqlite3.connect(folder.parent / "collection.media.db2")) as db:
        db.execute("create table media(fname text primary key, csum text)")
        db.executemany("insert into media values(?, 'pair')", [("used.mp3",), ("a.mp3",)])
        db.commit()
    mw.col.db.all.return_value = [
        (91, "word\x1f[sound:used.mp3]"),
        (92, "[sound:a.mp3][sound:a.mp3]"),
    ]
    notes = {
        nid: SimpleNamespace(fields=text.split("\x1f"), mod=0)
        for nid, text in mw.col.db.all.return_value
    }
    mw.col.get_note.side_effect = notes.__getitem__
    if case != "periodic":
        cleanup.sync_started()
    finish_media(cleanup, mw)
    if case != "periodic":
        cleanup.sync_finished()
    cleanup.media_progress("中止" if case == "failed" else "同期が完了しました")
    if case == "interrupted":
        while queue and not mw.col.db.all.called:
            queue.pop(0)()
        cleanup.sync_started()
    drain()
    if case == "paired":
        mw.col.update_notes.assert_called_once()
        mw.col.media.trash_files.assert_called_once_with(["used.mp3"])
        assert notes[91].fields == ["word", "[sound:a.mp3]"]
        assert notes[92].fields == ["[sound:a.mp3]"]
        cleanup.show_last()
        report = addon.showText.call_args.args[0]
        assert "重複" in report and "used.mp3" in report and "a.mp3" in report
        assert (folder / "orphan.jpg").exists()
    elif case == "off":
        mw.col.update_notes.assert_called_once_with([notes[92]])
        assert notes[91].fields == ["word", "[sound:used.mp3]"]
        assert notes[92].fields == ["[sound:a.mp3]"]
        mw.col.media.trash_files.assert_not_called()
    else:
        mw.col.update_notes.assert_not_called()
        mw.col.media.trash_files.assert_not_called()


@pytest.mark.parametrize(
    "case",
    ["paired", "periodic", "failed", "off", "refs_off", "disabled_late", "edited", "new_sync"],
)
def test_repeat_cleanup_is_independent_and_requires_successful_paired_sync(unused, case):
    cleanup, mw, queue, drain = unused
    config = {
        "automatic": True,
        "remove_missing_references": False,
        "trash_unused_media": False,
        "deduplicate_media": False,
    }
    if case == "off":
        config["deduplicate_references"] = False
    if case == "refs_off":
        config["remove_references"] = False
    mw.addonManager.getConfig.return_value = config
    sound = "[sound:used.mp3]"
    note = mw.col.get_note.return_value
    note.fields = [sound, sound + "<br>" + sound + "[sound:gone.mp3]"]
    mw.col.db.all.return_value = [(91, "\x1f".join(note.fields))]
    if case != "periodic":
        cleanup.sync_started()
    finish_media(cleanup, mw)
    if case != "periodic":
        cleanup.sync_finished()
    cleanup.media_progress("中止" if case == "failed" else "同期が完了しました")
    if case in ("disabled_late", "edited", "new_sync"):
        while queue and not mw.col.db.all.called:
            queue.pop(0)()
        assert mw.col.db.all.called
        if case == "disabled_late":
            config["deduplicate_references"] = False
        elif case == "edited":
            note.mod = int(addon.time.time())
        else:
            cleanup.sync_started()
    drain()
    mw.col.media.trash_files.assert_not_called()
    if case == "paired":
        mw.col.update_notes.assert_called_once_with([note])
        assert note.fields == [sound, sound + "<br>[sound:gone.mp3]"]
        cleanup.show_last()
        assert "重複した参照 1 件" in addon.showText.call_args.args[0]
    else:
        mw.col.update_notes.assert_not_called()


def test_sync_inventory_does_not_hold_the_review_queue(unused, monkeypatch):
    cleanup, mw, _, drain = unused
    queued = mw.taskman.run_in_background.side_effect
    lane = []
    seen = []

    def dispatch(task, done, uses_collection=True):
        def run():
            lane.append(uses_collection)
            try:
                return task()
            finally:
                lane.pop()

        queued(run, done, uses_collection)

    def probe(scan):
        def run(view, *args, **kwargs):
            seen.append((lane[-1], view is mw.col))
            return scan(view, *args, **kwargs)

        return run

    mw.taskman.run_in_background.side_effect = dispatch
    monkeypatch.setattr(addon, "find_references", probe(addon.find_references))
    monkeypatch.setattr(addon, "find_unused", probe(addon.find_unused))
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    drain()
    assert seen == [(False, False), (False, False)]
    mw.col.media.trash_files.assert_called_once_with(["orphan.jpg"])


@pytest.mark.parametrize("when", ["before_scan", "after_scan", "editor"])
def test_automatic_cleanup_waits_for_review_or_editor_then_saves_without_modal(syncing, when):
    cleanup, mw, queue, drain = syncing
    addon.operations.QueryOp.reset_mock()
    addon.operations.on_op_finished.reset_mock()
    finish_media(cleanup, mw)
    cleanup.media_progress("同期が完了しました")
    if when == "after_scan":
        # Resume reviewing just as the background worker returns its result.
        while not mw.col.db.all.called:
            queue.pop(0)()
        assert addon.operations.QueryOp.called
    if when == "editor":
        mw.app.activeWindow.return_value = object()
    else:
        mw.state = "review"
    for _ in range(6):
        queue.pop(0)()
    if when != "after_scan":
        mw.col.db.all.assert_not_called()
    mw.col.update_notes.assert_not_called()
    assert cleanup.running is not None
    mw.state = "deckBrowser"
    mw.app.activeWindow.return_value = mw
    drain()
    assert cleanup.running is None
    mw.col.update_notes.assert_called_once()
    addon.operations.CollectionOp.assert_not_called()
    addon.operations.on_op_finished.assert_called_once()
    assert (
        addon.operations.on_op_finished.call_args.args[1].changes
        is mw.col.update_notes.return_value
    )
    assert cleanup.cache
    cleanup.profile_closed()
    assert not cleanup.cache


def test_damage_candidates_only_read_from_snapshot(app, monkeypatch):
    cleanup, mw, _, drain = app
    mock_db = Mock()
    mock_db.list.return_value = [1]
    mw.col.get_note.return_value.fields = ["[sound:bad.mp3]", "answer"]
    monkeypatch.setattr(
        "broken_media_cleanup.snapshot.snapshot",
        lambda *args: nullcontext(SimpleNamespace(db=mock_db)),
    )
    cleanup.profile_opened()
    drain()
    mock_db.list.assert_called_once()
    mw.col.db.list.assert_not_called()
    mw.col.update_notes.assert_called_once()
    assert mw.col.get_note.return_value.fields == ["", "answer"]


def test_interrupted_snapshot_is_retried_without_advancing_checkpoint(app, monkeypatch):
    from broken_media_cleanup.snapshot import SnapshotChanged

    cleanup, mw, _, drain = app
    copies = Mock(side_effect=SnapshotChanged)
    monkeypatch.setattr("broken_media_cleanup.snapshot.snapshot", copies)
    cleanup.profile_opened()
    drain()
    assert copies.call_count == 3
    assert not mw.pm.profile and cleanup.running is None
    mw.col.media.trash_files.assert_not_called()


def test_new_sync_cancels_delayed_automatic_cleanup(app):
    cleanup, mw, queue, drain = app
    mw.state = "review"
    cleanup.profile_opened()
    for _ in range(4):
        queue.pop(0)()
    cleanup.sync_started()
    mw.state = "deckBrowser"
    drain()
    mw.col.media.trash_files.assert_not_called()
    assert not mw.pm.profile
    cleanup.sync_finished()
    drain()
    mw.col.media.trash_files.assert_called_once()


def test_large_unused_cleanup_yields_the_collection_between_batches(unused):
    cleanup, mw, queue, drain = unused
    folder = addon.Path(mw.col.media.dir())
    for i in range(140):
        (folder / f"orphan-{i}.jpg").write_bytes(b"unused")
    cleanup.sync_started()
    finish_media(cleanup, mw)
    cleanup.sync_finished()
    cleanup.media_progress("同期が完了しました")
    while queue and not mw.col.media.trash_files.called:
        queue.pop(0)()
    moved = mw.col.media.trash_files.call_count
    assert 0 < moved < 141
    mw.state = "review"
    for _ in range(3):
        queue.pop(0)()
    assert mw.col.media.trash_files.call_count == moved
    mw.state = "deckBrowser"
    drain()
    assert mw.col.media.trash_files.call_count == 141
    assert "未使用メディア 141 件" in cleanup.last
    assert (folder / "used.mp3").exists()
    addon.operations.CollectionOp.assert_not_called()
