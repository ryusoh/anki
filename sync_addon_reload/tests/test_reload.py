from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import pytest

from sync_addon_reload.reload import ReloadSession


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    addons = []

    def install(name, source, **files):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "__init__.py").write_text(source)
        for filename, text in files.items():
            path = directory / filename
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        addons.append(SimpleNamespace(dir_name=name, enabled=True, compatible=lambda: True))
        return importlib.import_module(name)

    yield SimpleNamespace(
        install=install, all_addon_meta=lambda: addons, addonsFolder=lambda: str(tmp_path)
    )
    for meta in addons:
        for key in list(sys.modules):
            if key.partition(".")[0] == meta.dir_name:
                sys.modules.pop(key)


def test_updates_imported_callback_in_place_without_repeating_startup(manager, tmp_path):
    helper = "def label(): return 'old'\n"
    addon = manager.install(
        "demo_button",
        "from .helper import label\nbuttons = []\nbuttons.append(label)\n",
        **{"helper.py": helper},
    )
    session = ReloadSession(manager)
    buttons = addon.buttons
    assert session.reload_changed(manager).updated == []

    path = tmp_path / "demo_button/helper.py"
    path.write_text(helper.replace("old", "new"))
    assert buttons[0]() == "old"
    assert session.reload_changed(manager).updated == ["demo_button"]
    assert addon.buttons is buttons
    assert [button() for button in buttons] == ["new"]
    assert session.reload_changed(manager).updated == []


def test_bound_method_keeps_instance_state_and_accepts_repeated_edits(manager, tmp_path):
    source = """\
class Renderer:
    def render(self):
        return self.count + 1
"""
    addon = manager.install("demo_view", source)
    view = addon.Renderer()
    view.count = 10
    render = view.render
    session = ReloadSession(manager)
    for increment in (2, 3):
        (tmp_path / "demo_view/__init__.py").write_text(source.replace("1", str(increment)))
        assert session.reload_changed(manager).updated == ["demo_view"]
        assert render() == 10 + increment


@pytest.mark.parametrize(
    "edit",
    [
        "def label(new_arg): return new_arg",
        "def label(): return 'new'\nbuttons.append(label)",
        "def label(): yield 'new'",
        "@wrap\ndef label(): return 'new'",
    ],
)
def test_startup_or_incompatible_changes_require_restart(manager, tmp_path, edit):
    addon = manager.install("demo_setup", "def label(): return 'old'")
    session = ReloadSession(manager)
    (tmp_path / "demo_setup/__init__.py").write_text(edit)
    assert session.reload_changed(manager).restart == ["demo_setup"]
    assert addon.label() == "old"


def test_broken_update_is_isolated_per_package_and_retried(manager, tmp_path):
    source = "def label(): return 'old'"
    new = source.replace("old", "new")
    addon = manager.install(
        "demo_multi",
        source + "\nfrom .helper import value",
        **{"helper.py": "def value(): return 1"},
    )
    other = manager.install("demo_other", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_multi/__init__.py").write_text(new + "\nfrom .helper import value")
    (tmp_path / "demo_other/__init__.py").write_text(new)
    path = tmp_path / "demo_multi/helper.py"
    path.write_text("def value(): return (")
    result = session.reload_changed(manager)
    assert result.failed == ["demo_multi"]
    assert result.updated == ["demo_other"]
    assert other.label() == "new"
    assert addon.label() == "old"
    assert addon.value() == 1
    path.write_text("def value(): return 2")
    assert session.reload_changed(manager).updated == ["demo_multi"]
    assert addon.label() == "new"
    assert addon.value() == 2


@pytest.mark.parametrize(
    ("name", "path", "cache"),
    [
        ("stats_page_customizer", "injected.js", "JS_CODE"),
        ("animated_glass_background", "web/glass_effect.js", "_glass_effect_js"),
        ("background_cpu_governor", "web/governor.js", "_governor_js_cache"),
    ],
)
def test_refreshes_cached_scripts_for_the_next_webview(
    manager, tmp_path, monkeypatch, name, path, cache
):
    monkeypatch.delitem(sys.modules, name, raising=False)
    addon = manager.install(name, f"{cache} = 'old()'", **{path: "old()"})
    session = ReloadSession(manager)
    script = tmp_path / name / path
    script.write_text("")
    assert session.reload_changed(manager).failed == [name]
    assert getattr(addon, cache) == "old()"

    script.write_text("new()")
    assert session.reload_changed(manager).updated == [name]
    assert getattr(addon, cache) == "new()"
    assert session.reload_changed(manager).updated == []


def test_ignores_disabled_incompatible_and_unloaded_addons(manager, tmp_path):
    source = "def label(): return 'old'"
    names = ["demo_disabled", "demo_incompatible", "demo_unloaded"]
    loaded = [manager.install(name, source) for name in names]
    session = ReloadSession(manager)
    for name in names:
        (tmp_path / name / "__init__.py").write_text(source.replace("old", "new"))
    disabled, incompatible, unloaded = manager.all_addon_meta()
    disabled.enabled = False
    incompatible.compatible = lambda: False
    sys.modules.pop(unloaded.dir_name)
    result = session.reload_changed(manager)
    assert not result.updated and not result.failed and not result.restart
    assert [module.label() for module in loaded] == ["old"] * 3
    assert unloaded.dir_name not in sys.modules


def test_import_time_result_cannot_be_updated_by_swapping_the_function(manager, tmp_path):
    source = "def setup(): return 'old'\nmenu = setup()"
    addon = manager.install("demo_menu", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_menu/__init__.py").write_text(source.replace("old", "new"))
    result = session.reload_changed(manager)
    assert result.restart == ["demo_menu"]
    assert not result.updated
    assert addon.menu == addon.setup() == "old"


def test_reloader_does_not_patch_itself(manager, tmp_path, monkeypatch):
    from sync_addon_reload import reload

    directory = tmp_path / "sync_addon_reload"
    directory.mkdir()
    path = directory / "reload.py"
    path.write_text("def label(): return 'old'")
    monkeypatch.setattr(reload, "__file__", str(path))
    monkeypatch.setattr(
        manager,
        "all_addon_meta",
        lambda: [
            SimpleNamespace(dir_name="sync_addon_reload", enabled=True, compatible=lambda: True)
        ],
    )
    session = ReloadSession(manager)
    path.write_text("def label(): return 'new'")
    assert session.reload_changed(manager).restart == ["sync_addon_reload"]
