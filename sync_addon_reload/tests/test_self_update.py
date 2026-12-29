"""Exercise the installed hooks on a disposable copy of the reloader."""

from __future__ import annotations

import importlib
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import aqt
import pytest


@pytest.fixture
def installed(tmp_path, monkeypatch):
    names = ("demo_other", "demo_reloader")
    root = tmp_path / "demo_reloader"
    root.mkdir()
    for path in Path(__file__).parents[1].glob("*.py"):
        shutil.copyfile(path, root / path.name)
    other = tmp_path / "demo_other"
    other.mkdir()
    path = other / "__init__.py"
    path.write_text("LIMIT = 1\ndef label(): return LIMIT")
    monkeypatch.syspath_prepend(str(tmp_path))
    hooks = SimpleNamespace(
        main_window_did_init=[], webview_did_receive_js_message=[], profile_will_close=[]
    )
    monkeypatch.setattr(aqt, "gui_hooks", hooks)
    mw = Mock()
    monkeypatch.setattr(aqt, "mw", mw, raising=False)
    mw.addonManager.addonsFolder.return_value = str(tmp_path)
    mw.addonManager.all_addon_meta.return_value = [
        SimpleNamespace(dir_name=name, enabled=True, compatible=lambda: True) for name in names
    ]
    addon = importlib.import_module("demo_other")
    package = importlib.import_module("demo_reloader")
    package.tooltip = tip = Mock()
    hooks.main_window_did_init[0]()
    original = {name: list(values) for name, values in vars(hooks).items()}

    def click():
        tip.reset_mock()
        mw.progress.single_shot.reset_mock()
        handled = (False, None)
        message = hooks.webview_did_receive_js_message[0]
        assert message(handled, "sync", SimpleNamespace(toolbar=mw.toolbar)) is handled
        mw.progress.single_shot.assert_called_once()
        mw.progress.single_shot.call_args.args[1]()
        assert vars(hooks) == original
        return tip.call_args.args[0] if tip.called else ""

    try:
        yield root, package, addon, path, click
    finally:
        for key in list(sys.modules):
            if key.partition(".")[0] in names:
                sys.modules.pop(key)


def test_self_update_uses_fresh_code_for_other_pending_edits_on_same_click(installed):
    root, package, addon, path, click = installed
    callback = addon.label
    entry = root / "__init__.py"
    entry.write_text(entry.read_text().replace("再読み込みしました", "updated"))
    engine = root / "patch.py"
    source = engine.read_text()
    stamp = engine.stat()
    constants = "LIMIT = 1\n"
    for number in (4, 5):
        engine.write_text(
            source.replace(
                "self.bindings[module, name] = literal(node)",
                f"self.bindings[module, name] = {number}            ",
            )
        )
        os.utime(engine, (stamp.st_atime, stamp.st_mtime))
        constants += f"VALUE{number} = 0\n"
        path.write_text(constants + f"def label(): return VALUE{number}")
        message = click()
        assert callback() == number
        assert "updated" in message and "demo_reloader" in message and "demo_other" in message
        assert type(package._session) is package.reload.ReloadSession
        assert click() == ""


@pytest.mark.parametrize(
    "broken", ["def invalid(:", "from .missing import helper", "raise RuntimeError('startup')"]
)
def test_broken_update_restores_the_last_engine_and_retries(installed, broken):
    root, package, addon, path, click = installed
    old = package._session
    modules = {key: value for key, value in sys.modules.items() if key.startswith("demo_reloader.")}
    finders = list(sys.meta_path)
    entry = root / "__init__.py"
    entry.write_text(entry.read_text().replace("再読み込みしました", "new notice"))
    engine = root / "reload.py"
    source = engine.read_text()
    engine.write_text(source + "\n" + broken)
    path.write_text("LIMIT = 8\ndef label(): return LIMIT")
    message = click()
    assert addon.label() == 8
    assert "失敗" in message and "demo_reloader" in message and "new notice" not in message
    assert package._session is old and sys.meta_path == finders
    for name, module in modules.items():
        assert sys.modules[name] is module
        assert getattr(package, name.split(".")[1]) is module
    engine.write_text(source + "\nVERSION = 2")
    assert "new notice" in click()
    assert package.reload.VERSION == 2 and package._session is not old
    assert click() == ""


def test_hook_registration_edits_stay_pending_without_repeated_warnings(installed):
    root, package, addon, path, click = installed
    original = package._session
    entry = root / "__init__.py"
    source = entry.read_text()
    entry.write_text(source + "\ngui_hooks.profile_will_close.append(cancel_pending)")
    assert "demo_reloader" in click()
    assert package._session is original
    assert click() == ""
    entry.write_text(source.replace("再読み込みしました", "updated"))
    assert "updated" in click()
    assert click() == ""


def test_self_update_cannot_uninstall_its_sync_handler(installed):
    root, package, _, _, click = installed
    session = package._session
    entry = root / "__init__.py"
    source = entry.read_text()
    entry.write_text(
        source.replace("gui_hooks.webview_did_receive_js_message.append(on_message)", "")
    )
    assert "次回" in click()
    assert package._session is session and click() == ""
    entry.write_text(source.replace("再読み込みしました", "updated"))
    assert "updated" in click()


@pytest.mark.parametrize(
    ("statement", "label"),
    [
        ("from . import extra", "extra.LABEL"),
        ("from . import extra as helper", "helper.LABEL"),
        ("from .extra import LABEL as notice", "notice"),
    ],
)
def test_entry_imports_follow_private_modules_across_updates(installed, statement, label):
    root, package, addon, path, click = installed
    entry = root / "__init__.py"
    helper = root / "extra.py"
    helper.write_text('LABEL = "first"')
    entry.write_text(entry.read_text().replace('"再読み込みしました"', label) + "\n" + statement)
    assert "first" in click()
    helper.write_text('LABEL = "second"')
    assert "second" in click()
    engine = root / "reload.py"
    engine.write_text(engine.read_text() + "\nVERSION = 2")
    assert "second" in click()
    assert package.reload.VERSION == 2
    assert click() == ""


def test_pending_edits_survive_an_engine_change(installed):
    root, package, addon, path, click = installed
    path.write_text("def label(arg): return arg")
    assert "demo_other" in click()
    engine = root / "reload.py"
    engine.write_text(engine.read_text() + "\nfrom .extra import VERSION")
    helper = root / "extra.py"
    helper.write_text("VERSION = 1")
    message = click()
    assert "demo_reloader" in message and "demo_other" not in message
    assert package.reload.VERSION == 1
    assert addon.label() == 1 and click() == ""
    helper.write_text("VERSION = 2")
    path.write_text("LIMIT = 7\ndef label(): return LIMIT")
    message = click()
    assert "demo_other" in message and "demo_reloader" in message
    assert addon.label() == 7 and package.reload.VERSION == 2
    assert click() == ""


def test_upgrade_an_older_session_only_after_manual_sync(installed):
    root, package, addon, path, click = installed
    session = package._session
    del session._warned
    original = session.reload_changed = Mock()
    path.write_text("LIMIT = 6\ndef label(): return LIMIT")
    engine = root / "reload.py"
    engine.write_text(engine.read_text() + "\nVERSION = 3")
    package.self_update.enable_on_next_sync()
    package.self_update.enable_on_next_sync()
    assert package._session is session and not hasattr(package.reload, "VERSION")
    assert addon.label() == 1
    message = click()
    assert "demo_reloader" in message and "demo_other" in message
    assert package.reload.VERSION == 3 and addon.label() == 6
    original.assert_not_called()
    assert click() == ""


def test_private_module_cannot_register_another_hook(installed):
    root, package, addon, path, click = installed
    engine = root / "reload.py"
    old = package._session
    engine.write_text(
        engine.read_text()
        + "\nfrom aqt import gui_hooks\ngui_hooks.profile_will_close.append(lambda: None)"
    )
    assert "demo_reloader" in click()
    assert package._session is old
    assert click() == ""


def test_incompatible_session_cannot_take_over(installed):
    root, package, addon, path, click = installed
    old = package._session
    engine = root / "reload.py"
    source = engine.read_text()
    engine.write_text(
        source.replace(
            "def reload_changed(self, manager: Any)",
            "def reload_changed(self, manager: Any, extra: Any)",
        )
    )
    assert "demo_reloader" in click()
    assert package._session is old
    engine.write_text(source + "\nVERSION = 4")
    assert "demo_reloader" in click()
    assert package.reload.VERSION == 4


def test_self_updates_do_not_keep_every_old_loader_alive(installed):
    import gc
    import weakref

    root, package, addon, path, click = installed
    loader = weakref.ref(package.self_update._Loader)
    engine = root / "self_update.py"
    engine.write_text(engine.read_text() + "\nVERSION = 2")
    assert "demo_reloader" in click()
    assert package.self_update.VERSION == 2
    gc.collect()
    assert loader() is None


def test_one_time_upgrade_restores_legacy_session_and_retries_after_failure(installed, monkeypatch):
    from sync_addon_reload import self_update

    root, package, addon, path, click = installed
    # The console imports the current updater into a previously loaded package.
    monkeypatch.setattr(self_update, "__package__", package.__name__)
    legacy = package._session
    del legacy._warned
    original = legacy.reload_changed = Mock(return_value=package.Result())
    path.write_text("LIMIT = 9\ndef label(): return LIMIT")
    engine = root / "reload.py"
    source = engine.read_text()
    engine.write_text(source + "\nfrom .missing import VALUE")

    assert "queued" in self_update.enable_on_next_sync()
    assert click() == ""
    original.assert_called_once()
    assert package._session is legacy and addon.label() == 1

    engine.write_text(source + "\nVERSION = 9")
    assert "demo_reloader" in click()
    assert package.reload.VERSION == 9 and addon.label() == 9
    assert package._session is not legacy and click() == ""
    original.assert_called_once()
