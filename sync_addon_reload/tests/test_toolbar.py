from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import aqt
import pytest

import sync_addon_reload


@pytest.fixture
def toolbar(tmp_path, monkeypatch):
    hooks = SimpleNamespace(
        main_window_did_init=[],
        webview_did_receive_js_message=[],
        profile_will_close=[],
        sync_will_start=[],
        sync_did_finish=[],
    )
    monkeypatch.setattr(aqt, "gui_hooks", hooks)
    monkeypatch.setattr(aqt, "mw", None, raising=False)
    importlib.reload(sync_addon_reload)
    mw = Mock()
    mw.addonManager.addonsFolder.return_value = str(tmp_path)
    monkeypatch.setattr(aqt, "mw", mw)
    info = SimpleNamespace(dir_name="demo_sync", enabled=True, compatible=lambda: True)
    mw.addonManager.all_addon_meta.return_value = [info]
    directory = tmp_path / "demo_sync"
    directory.mkdir()
    path = directory / "__init__.py"
    path.write_text("def label(): return 'old'")
    monkeypatch.syspath_prepend(str(tmp_path))
    addon = importlib.import_module("demo_sync")
    tip = Mock()
    monkeypatch.setattr(sync_addon_reload, "tooltip", tip)
    try:
        hooks.main_window_did_init[0]()
        path.write_text("def label(): return 'new'")
        yield hooks, mw, addon, tip
    finally:
        sys.modules.pop("demo_sync")


def test_only_the_ankiweb_toolbar_click_schedules_a_refresh(toolbar):
    hooks, mw, addon, tip = toolbar
    context = SimpleNamespace(toolbar=mw.toolbar)
    message = hooks.webview_did_receive_js_message[0]
    unhandled = (False, None)
    handled = (True, "custom")
    assert message(handled, "sync", context) is handled
    assert message(unhandled, "stats", context) is unhandled
    assert message(unhandled, "sync", SimpleNamespace(toolbar=object())) is unhandled
    assert message(unhandled, "sync", None) is unhandled
    assert not hooks.sync_will_start and not hooks.sync_did_finish
    mw.progress.single_shot.assert_not_called()
    assert addon.label() == "old"

    assert message(unhandled, "sync", context) is unhandled
    mw.progress.single_shot.assert_called_once()
    mw.progress.single_shot.call_args.args[1]()
    assert addon.label() == "new"
    assert "demo_sync" in tip.call_args.args[0]
    mw.on_sync_button_clicked.assert_not_called()
    mw.reset.assert_not_called()

    message(unhandled, "sync", context)
    mw.progress.single_shot.call_args.args[1]()
    tip.assert_called_once()


def test_queued_refresh_expires_when_the_profile_closes(toolbar):
    hooks, mw, addon, tip = toolbar
    hooks.webview_did_receive_js_message[0](
        (False, None), "sync", SimpleNamespace(toolbar=mw.toolbar)
    )
    hooks.profile_will_close[0]()
    mw.progress.single_shot.call_args.args[1]()
    assert addon.label() == "old"
    tip.assert_not_called()


def test_failed_timer_cannot_block_ankiweb_sync(toolbar):
    hooks, mw, addon, tip = toolbar
    mw.progress.single_shot.side_effect = RuntimeError("timer unavailable")
    unhandled = (False, None)
    assert (
        hooks.webview_did_receive_js_message[0](
            unhandled, "sync", SimpleNamespace(toolbar=mw.toolbar)
        )
        is unhandled
    )
    assert addon.label() == "old"


def test_repeated_clicks_only_apply_the_latest_queued_refresh(toolbar):
    hooks, mw, addon, tip = toolbar
    message = hooks.webview_did_receive_js_message[0]
    context = SimpleNamespace(toolbar=mw.toolbar)
    for _ in range(2):
        message((False, None), "sync", context)
    first, second = mw.progress.single_shot.call_args_list
    first.args[1]()
    assert addon.label() == "old"
    second.args[1]()
    assert addon.label() == "new"
    tip.assert_called_once()


def test_restart_notice_only_repeats_for_a_new_change(toolbar, tmp_path):
    hooks, mw, addon, tip = toolbar
    path = tmp_path / "demo_sync/__init__.py"
    context = SimpleNamespace(toolbar=mw.toolbar)

    def click():
        hooks.webview_did_receive_js_message[0]((False, None), "sync", context)
        mw.progress.single_shot.call_args.args[1]()

    path.write_text("def label(arg): return arg")
    click()
    click()
    tip.assert_called_once()
    assert "demo_sync" in tip.call_args.args[0]
    assert "次回の Anki 起動時に反映" in tip.call_args.args[0]
    assert addon.label() == "old"
    path.write_text("def label(arg): return str(arg)")
    click()
    assert tip.call_count == 2
    path.write_text("def label(): return 'fixed'")
    click()
    assert addon.label() == "fixed"
    assert tip.call_count == 3
    path.write_text("def label(arg): return str(arg)")
    click()
    assert tip.call_count == 4
