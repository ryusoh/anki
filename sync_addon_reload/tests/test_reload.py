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


@pytest.fixture
def browser_menu(manager, tmp_path, monkeypatch):
    # Anki's wrap() keeps the nested function from startup alive.
    for name in list(sys.modules):
        if name.partition(".")[0] == "awesome_tts":
            monkeypatch.delitem(sys.modules, name)
    source = """\
def browser_menus():
    def update_title_wrapper(browser):
        return browser.findChildren()
    return update_title_wrapper
"""
    addon = manager.install(
        "awesome_tts",
        "from . import awesometts\ninstalled = awesometts.browser_menus()\n",
        **{"awesometts/__init__.py": source},
    )
    session = ReloadSession(manager)
    path = tmp_path / "awesome_tts/awesometts/__init__.py"

    def sync(edit):
        path.write_text(edit)
        return session.reload_changed(manager)

    return addon, source, sync


def test_sync_updates_awesome_tts_callback_already_wrapped_at_startup(browser_menu):
    addon, source, sync = browser_menu
    callback = addon.installed
    browser = SimpleNamespace(findChildren=lambda: "slow", actions="fast")
    assert callback(browser) == "slow"
    edit = source.replace("browser.findChildren()", "browser.actions")
    assert sync(edit).updated == ["awesome_tts"]
    assert addon.installed is callback and callback(browser) == "fast"
    assert sync(edit).updated == []
    assert sync(source).updated == ["awesome_tts"]
    assert callback(browser) == "slow"


@pytest.mark.parametrize("problem", ["signature", "ambiguous", "setup"])
def test_unsafe_browser_menu_reload_keeps_the_original_callback(browser_menu, problem):
    addon, source, sync = browser_menu
    factory = addon.awesometts.browser_menus
    original = factory.__code__
    edit = source.replace("browser.findChildren()", "browser.actions")
    if problem == "signature":
        edit = edit.replace("wrapper(browser)", "wrapper(browser, required)")
    elif problem == "ambiguous":
        addon.another_callback = factory()
    else:
        edit = edit.replace("return update_title_wrapper", "return None")
    assert sync(edit).restart == ["awesome_tts"]
    assert factory.__code__ is original
    assert addon.installed(SimpleNamespace(findChildren=lambda: "slow")) == "slow"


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


def test_optional_signature_edits_preserve_bound_callbacks_and_defaults(manager, tmp_path):
    source = """\
from __future__ import annotations
class Cleanup:
    def collect(self, mw: object, cache=[]) -> None:
        return None
"""
    addon = manager.install("demo_signature", source)
    session = ReloadSession(manager)
    callback = addon.Cleanup().collect
    cached = callback.__defaults__[0]
    path = tmp_path / "demo_signature/__init__.py"
    path.write_text(
        source.replace(
            "cache=[]) -> None", "cache=[], done: object | None = None, *, size=1) -> bool"
        ).replace("return None", "return mw, cache, done, size")
    )
    assert session.reload_changed(manager).updated == ["demo_signature"]
    assert callback(mw=3) == (3, [], None, 1)
    assert callback(4, cached, "done", size=2) == (4, [], "done", 2)
    assert callback(4)[1] is cached
    assert callback.__annotations__ == {"mw": "object", "done": "object | None", "return": "bool"}
    path.write_text(path.read_text().replace("size=1", "size=9, retry=False"))
    assert session.reload_changed(manager).updated == ["demo_signature"]
    assert callback(5)[-1] == 9 and callback(5)[1] is cached
    assert callback.__kwdefaults__ == {"size": 9, "retry": False}


@pytest.mark.parametrize(
    "params",
    [
        "value, required, *, flag=True",
        "value, *, flag",
        "other, *, flag=True",
        "value, /, *, flag=True",
        "value",
        "value, *, flag=True, unsafe=events.append(1)",
    ],
)
def test_unsafe_signatures_leave_all_callbacks_intact(manager, tmp_path, params):
    source = "events = []\ndef show(value, *, flag=True): return flag\ndef saved(): return 1"
    addon = manager.install("demo_unsafe", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_unsafe/__init__.py"
    path.write_text(source.replace("value, *, flag=True", params).replace("return 1", "return 2"))
    assert session.reload_changed(manager).restart == ["demo_unsafe"]
    assert addon.show(value=3) is True and addon.saved() == 1
    assert addon.events == []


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


def test_partial_reloader_without_its_entry_point_requires_restart(manager, tmp_path, monkeypatch):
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


def test_add_helper_to_live_callback_then_edit_it_again(manager, tmp_path):
    source = "def label(): return 'old'\nbuttons = [label]\n"
    addon = manager.install("demo_helper", source)
    session = ReloadSession(manager)
    button = addon.buttons[0]
    path = tmp_path / "demo_helper/__init__.py"
    updated = """\
def label(): return decorate('sync')
buttons = [label]

def decorate(text: str, suffix='!', *, count=2) -> str:
    return text + suffix * count
"""
    path.write_text(updated)
    assert session.reload_changed(manager).updated == ["demo_helper"]
    assert addon.buttons == [button]
    assert button() == "sync!!"
    helper = addon.decorate
    assert helper.__annotations__ == {"text": str, "return": str}
    path.write_text(updated.replace("text + suffix", "text.upper() + suffix"))
    assert session.reload_changed(manager).updated == ["demo_helper"]
    assert helper is addon.decorate
    assert helper("click", "?", count=1) == "CLICK?"
    assert button() == "SYNC!!"


def test_change_add_and_remove_imports_in_a_live_callback(manager, tmp_path):
    source = "from math import floor as round_value\ndef label(): return round_value(2.5)"
    addon = manager.install("demo_import", source)
    session = ReloadSession(manager)
    callback = addon.label
    path = tmp_path / "demo_import/__init__.py"
    path.write_text(source.replace("floor", "ceil"))
    assert session.reload_changed(manager).updated == ["demo_import"]
    assert callback() == 3
    path.write_text("import math as numbers\ndef label(): return numbers.sqrt(9)")
    assert session.reload_changed(manager).updated == ["demo_import"]
    assert not hasattr(addon, "round_value")
    assert callback() == 3.0


def test_failed_import_does_not_publish_any_edits_and_can_be_retried(manager, tmp_path):
    addon = manager.install("demo_retry", "def label(): return 'old'")
    session = ReloadSession(manager)
    path = tmp_path / "demo_retry/__init__.py"
    updated = """\
from math import nonexistent as convert
def helper(): return convert(4)
def label(): return helper()
"""
    path.write_text(updated)
    assert session.reload_changed(manager).failed == ["demo_retry"]
    assert addon.label() == "old"
    assert not hasattr(addon, "helper") and not hasattr(addon, "convert")
    path.write_text(updated.replace("nonexistent", "sqrt"))
    assert session.reload_changed(manager).updated == ["demo_retry"]
    assert addon.label() == 2


def test_import_a_new_function_from_an_already_loaded_sibling(manager, tmp_path):
    addon = manager.install(
        "demo_relative", "from . import helper\ndef label(): return 'old'", **{"helper.py": ""}
    )
    session = ReloadSession(manager)
    base = tmp_path / "demo_relative"
    (base / "helper.py").write_text("def new(): return 'new'")
    (base / "__init__.py").write_text(
        "from . import helper\nfrom .helper import new as name\ndef label(): return name()"
    )
    assert session.reload_changed(manager).updated == ["demo_relative"]
    assert addon.label() == "new"
    assert addon.name is addon.helper.new


def test_new_constants_and_changed_function_defaults_follow_literal_values(manager, tmp_path):
    source = """\
DAYS: int = 30
def due(days=DAYS, *, cutoff=DAYS): return days, cutoff
"""
    addon = manager.install("demo_days", source)
    session = ReloadSession(manager)
    existing = addon.due
    path = tmp_path / "demo_days/__init__.py"
    path.write_text(
        "UNIT = 'days'\n"
        + source.replace("30", "60").replace("return days,", "return UNIT, days,")
        + "def twice(days=DAYS): return 2 * days"
    )
    assert session.reload_changed(manager).updated == ["demo_days"]
    assert addon.DAYS == 60
    assert existing() == ("days", 60, 60)
    assert existing(14, cutoff=3) == ("days", 14, 3)
    assert addon.twice() == 120
    path.write_text(path.read_text().replace("60", "90"))
    assert session.reload_changed(manager).updated == ["demo_days"]
    assert addon.twice() == 180
    assert existing() == ("days", 90, 90)


def test_rebinds_from_imports_in_unchanged_modules(manager, tmp_path):
    addon = manager.install(
        "demo_alias",
        "from .view import limit as cap\ndef label(): return cap",
        **{
            "settings.py": "LIMIT = 7",
            "view.py": "from .settings import LIMIT as limit",
        },
    )
    session = ReloadSession(manager)
    (tmp_path / "demo_alias/settings.py").write_text("LIMIT = 12")
    assert session.reload_changed(manager).updated == ["demo_alias"]
    assert addon.label() == addon.view.limit == addon.settings.LIMIT == 12


def test_does_not_replace_literal_used_to_initialize_cached_state(manager, tmp_path):
    source = "LIMIT = 7\ncache = [LIMIT]\ndef value(): return LIMIT"
    addon = manager.install("demo_cache", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_cache/__init__.py").write_text(source.replace("7", "12"))
    assert session.reload_changed(manager).restart == ["demo_cache"]
    assert addon.cache == [7] and addon.value() == 7


def test_new_helper_module_is_tracked_on_following_clicks(manager, tmp_path):
    addon = manager.install("demo_file", "def label(): return 'old'")
    session = ReloadSession(manager)
    base = tmp_path / "demo_file"
    (base / "__init__.py").write_text("from . import helper\ndef label(): return helper.name()")
    helper = base / "helper.py"
    helper.write_text("from __future__ import annotations\ndef name() -> str: return 'one'")
    assert session.reload_changed(manager).updated == ["demo_file"]
    assert addon.label() == "one"
    assert addon.helper.name.__annotations__ == {"return": "str"}
    helper.write_text(helper.read_text().replace("one", "two"))
    assert session.reload_changed(manager).updated == ["demo_file"]
    assert addon.label() == "two"


def test_does_not_execute_startup_code_in_a_new_import(manager, tmp_path):
    addon = manager.install("demo_side_effect", "def label(): return 'old'")
    session = ReloadSession(manager)
    base = tmp_path / "demo_side_effect"
    (base / "__init__.py").write_text(
        "from .setup import label as setup_label\ndef label(): return setup_label()"
    )
    (base / "setup.py").write_text(
        "from pathlib import Path\nPath(__file__).with_suffix('.ran').touch()\ndef label(): return 'new'"
    )
    assert session.reload_changed(manager).restart == ["demo_side_effect"]
    assert not (base / "setup.ran").exists()
    assert "demo_side_effect.setup" not in sys.modules
    assert addon.label() == "old"


def test_invalid_default_does_not_run_or_publish_helper(manager, tmp_path):
    source = "events = []\ndef label(): return 'old'\n"
    addon = manager.install("demo_default", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_default/__init__.py").write_text(
        source + "def helper(value=events.append(1)): return value"
    )
    assert session.reload_changed(manager).restart == ["demo_default"]
    assert not hasattr(addon, "helper")
    assert addon.events == []


def test_changed_import_does_not_leave_a_stale_binding_or_replace_startup_state(manager, tmp_path):
    source = "from math import floor as limit\ncached = limit(1.5)\ndef result(): return limit(2.5)"
    addon = manager.install("demo_bound_import", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_bound_import/__init__.py"
    path.write_text(source.replace("floor", "ceil"))
    assert session.reload_changed(manager).restart == ["demo_bound_import"]
    assert addon.cached == 1 and addon.result() == 2


def test_bad_sibling_import_does_not_leak_new_module_or_changed_constant(manager, tmp_path):
    addon = manager.install("demo_atomic", "COUNT = 1\ndef label(): return COUNT")
    session = ReloadSession(manager)
    base = tmp_path / "demo_atomic"
    (base / "__init__.py").write_text(
        "from .helper import label_text\nCOUNT = 2\ndef label(): return label_text(COUNT)"
    )
    path = base / "helper.py"
    path.write_text("from math import missing_value\ndef label_text(n): return str(n)")
    assert session.reload_changed(manager).failed == ["demo_atomic"]
    assert "demo_atomic.helper" not in sys.modules
    assert not hasattr(addon, "helper")
    assert addon.label() == 1
    path.write_text("def label_text(n): return str(n)")
    assert session.reload_changed(manager).updated == ["demo_atomic"]
    assert addon.label() == "2"


def test_imported_module_used_to_build_cache_does_not_stay_stale(manager, tmp_path):
    addon = manager.install(
        "demo_derived",
        "from . import settings\ncache = settings.LIMIT + 1",
        **{"settings.py": "LIMIT = 1"},
    )
    session = ReloadSession(manager)
    (tmp_path / "demo_derived/settings.py").write_text("LIMIT = 4")
    assert session.reload_changed(manager).restart == ["demo_derived"]
    assert addon.cache == 2 and addon.settings.LIMIT == 1


def test_new_annotated_constant_and_helper_can_share_a_new_import(manager, tmp_path):
    addon = manager.install("demo_type", "def label(): return 'old'")
    session = ReloadSession(manager)
    (tmp_path / "demo_type/__init__.py").write_text(
        "from builtins import int as Count\nLIMIT: Count = 5\n"
        "def repeat(n: Count = LIMIT): return str(n)\ndef label(): return repeat()"
    )
    assert session.reload_changed(manager).updated == ["demo_type"]
    assert addon.label() == "5"
    assert addon.repeat.__annotations__ == {"n": int}
    assert addon.__annotations__["LIMIT"] is int


def test_module_constant_used_for_default_in_an_unchanged_file(manager, tmp_path):
    addon = manager.install(
        "demo_module_default",
        "from . import settings\ndef value(limit=settings.LIMIT): return limit",
        **{"settings.py": "LIMIT = 1"},
    )
    session = ReloadSession(manager)
    callback = addon.value
    (tmp_path / "demo_module_default/settings.py").write_text("LIMIT = 4")
    assert session.reload_changed(manager).updated == ["demo_module_default"]
    assert callback() == addon.settings.LIMIT == 4


def test_wildcard_consumer_does_not_retain_a_stale_constant(manager, tmp_path):
    addon = manager.install(
        "demo_star",
        "from .settings import *\ndef value(): return LIMIT",
        **{"settings.py": "LIMIT = 1"},
    )
    session = ReloadSession(manager)
    (tmp_path / "demo_star/settings.py").write_text("LIMIT = 4")
    assert session.reload_changed(manager).restart == ["demo_star"]
    assert addon.value() == addon.settings.LIMIT == 1


def test_conflicting_helper_and_import_do_not_publish_either(manager, tmp_path):
    addon = manager.install("demo_shadow", "def label(): return 'old'")
    session = ReloadSession(manager)
    (tmp_path / "demo_shadow/__init__.py").write_text(
        "from math import sqrt as helper\ndef helper(): return 'new'\ndef label(): return helper()"
    )
    assert session.reload_changed(manager).restart == ["demo_shadow"]
    assert addon.label() == "old"
    assert not hasattr(addon, "helper")


def test_dotted_imports_sharing_the_same_name_load_both_modules(manager, tmp_path):
    source = "import demo_dotted.two\ndef label(): return demo_dotted.two.VALUE"
    addon = manager.install("demo_dotted", source, **{"one.py": "VALUE = 1", "two.py": "VALUE = 2"})
    session = ReloadSession(manager)
    (tmp_path / "demo_dotted/__init__.py").write_text(
        "import demo_dotted.one\n" + source + " + demo_dotted.one.VALUE"
    )
    assert session.reload_changed(manager).updated == ["demo_dotted"]
    assert addon.label() == 3


def test_new_constructor_fields_reach_existing_instances_before_new_methods(manager, tmp_path):
    source = """\
class SyncCleanup:
    def __init__(self):
        self.active = True

    def profile_closed(self):
        self.active = False

cleanup = SyncCleanup()
def close(): cleanup.profile_closed()
"""
    addon = manager.install("demo_cleanup", source)
    session = ReloadSession(manager)
    existing = addon.cleanup
    existing.active = False
    external = addon.SyncCleanup()
    close = existing.profile_closed
    path = tmp_path / "demo_cleanup/__init__.py"
    updated = source.replace(
        "self.active = True", "self.active = True\n        self._chromium: list = []"
    ).replace("self.active = False", "self.active = False\n        self._chromium.clear()")
    path.write_text(updated + "def helper(): return 'new'")
    result = session.reload_changed(manager)
    assert result.updated == ["demo_cleanup"]
    assert not result.restart and not result.failed
    assert existing is addon.cleanup and not existing.active
    assert existing._chromium == external._chromium == []
    existing._chromium.append(1)
    external._chromium.append(2)
    close()
    assert existing._chromium == [] and external._chromium == [2]
    assert addon.SyncCleanup()._chromium == []
    assert addon.helper() == "new"
    assert not session.reload_changed(manager).updated
    assert external._chromium == [2]


def test_new_module_state_is_initialized_once_and_preserved(manager, tmp_path):
    source = "events = []\nevents.append('startup')\ndef report(): return None\n"
    addon = manager.install("demo_state", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_state/__init__.py"
    update = "_pending = False\ncache: dict = dict()\nqueue = []\nseen = set()\n" + source.replace(
        "return None", "return _pending, cache, queue, seen"
    )
    path.write_text(update)
    assert session.reload_changed(manager).updated == ["demo_state"]
    assert addon.report() == (False, {}, [], set())
    assert addon.__annotations__["cache"] is dict
    cache = addon.cache
    cache["saved"] = 1
    addon._pending = True
    assert not session.reload_changed(manager).updated
    path.write_text(update + "last = None\n")
    assert session.reload_changed(manager).updated == ["demo_state"]
    assert addon.last is None and addon.cache is cache and addon.report()[0]
    assert addon.events == ["startup"]
    path.write_text(update.replace("_pending = False", "_pending = None") + "last = None\n")
    assert session.reload_changed(manager).restart == ["demo_state"]
    assert addon._pending is True


@pytest.mark.parametrize(
    "edit",
    [
        "busy = False",
        "extra = events.append('ran')",
        "extra = set()",
        "extra = dict()\nfrom collections import Counter as dict",
        "extra = 2\nextra = 3",
        "extra = 2\nimport os as extra",
        "__getattr__ = None",
        "extra = 2\nview = extra",
    ],
)
def test_state_conflicts_reject_entire_update(manager, tmp_path, edit):
    source = "events = []\nset = lambda: events.append('ran')\ndef report(): return 1\n"
    addon = manager.install("demo_collision", source)
    addon.busy = True
    session = ReloadSession(manager)
    path = tmp_path / "demo_collision/__init__.py"
    path.write_text(source.replace("return 1", "return 2") + edit)
    assert session.reload_changed(manager).restart == ["demo_collision"]
    assert addon.report() == 1 and addon.busy and not addon.events
    assert not hasattr(addon, "extra")


def test_constructor_adds_loaded_helper_without_replaying_setup(manager, tmp_path):
    source = """\
from . import chromium
registrations = []
class Cleanup:
    def __init__(self, hook):
        self.hook = hook
        self.active = False
        hook.append(self.close)

    def close(self):
        self.active = False

cleanup = Cleanup(registrations)
"""
    chrome = """\
class ChromiumCleanup:
    def __init__(self):
        self._target: object = None
        self.calls = []

    def cancel(self):
        self.calls.append('cancel')
"""
    addon = manager.install("demo_upgrade", source, **{"chromium.py": chrome})
    session = ReloadSession(manager)
    existing = addon.cleanup
    existing.active = True
    close = addon.registrations[0]
    updated = "from .chromium import ChromiumCleanup\n" + source.replace(
        "self.hook = hook", "self._chromium = ChromiumCleanup()\n        self.hook = hook"
    ).replace("def close(self):", "def close(self):\n        self._chromium.cancel()")
    path = tmp_path / "demo_upgrade/__init__.py"
    path.write_text(updated)
    assert session.reload_changed(manager).updated == ["demo_upgrade"]
    assert existing.active and addon.registrations == [close]
    assert type(existing._chromium) is addon.chromium.ChromiumCleanup
    assert existing._chromium._target is None
    close()
    assert existing._chromium.calls == ["cancel"]
    assert not existing.active
    assert addon.Cleanup([])._chromium.calls == []
    path.write_text(
        updated.replace("self.hook = hook", "self.queue = {}\n        self.hook = hook")
    )
    assert session.reload_changed(manager).updated == ["demo_upgrade"]
    assert existing.queue == {} and existing._chromium.calls == ["cancel"]
    assert addon.registrations == [close]


def test_changed_scalar_initializer_only_affects_future_instances(manager, tmp_path):
    source = """\
class State:
    def __init__(self):
        self.count = 1
        self.label: str = "old"

state = State()
"""
    addon = manager.install("demo_defaults", source)
    session = ReloadSession(manager)
    addon.state.count = 8
    path = tmp_path / "demo_defaults/__init__.py"
    path.write_text(source.replace("1", "2").replace("old", "new"))
    assert session.reload_changed(manager).updated == ["demo_defaults"]
    assert vars(addon.state) == {"count": 8, "label": "old"}
    assert vars(addon.State()) == {"count": 2, "label": "new"}


@pytest.mark.parametrize(
    "edit",
    [
        "self.token = []",
        "self.renamed = 1",
        "pass",
        "self.token = 1\n        events.append(self)",
        "self.token = 1\n        self.extra = register()",
        "self.token = 1\n        self.extra = Worker()",
        "self.token = 1\n        self.extra = self.token + 1",
        "self.token = 1\n        self.__private = []",
        "self.token = 1\n        self.value = []",
        "self.token = 1\n        self.extra = []\n        self.extra = 1",
    ],
)
def test_unsafe_constructor_keeps_entire_package_unchanged(manager, tmp_path, edit):
    source = """\
events = []
def register(): events.append(1)
class Worker:
    def __init__(self):
        register()

class State:
    def __init__(self):
        self.token = 1

    def value(self): return 'old'

state = State()
"""
    addon = manager.install("demo_reject", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_reject/__init__.py").write_text(
        source.replace("self.token = 1", edit).replace("old", "new") + "EXTRA = 5"
    )
    result = session.reload_changed(manager)
    assert result.restart == ["demo_reject"] and not result.updated
    assert not addon.events and not hasattr(addon, "EXTRA")
    assert addon.state.value() == "old"
    assert vars(addon.state) == vars(addon.State()) == {"token": 1}


@pytest.mark.parametrize(
    "structure",
    [
        "class State:\n    __slots__ = ('token', 'extra')",
        "class State:\n    extra = property(lambda self: 4)",
        "class State:\n    __setattr__ = object.__setattr__",
        "class Base: pass\nclass State(Base):",
        "class Meta(type): pass\nclass State(metaclass=Meta):",
    ],
)
def test_unsupported_instance_layout_requests_restart(manager, tmp_path, structure):
    source = structure + "\n    def __init__(self):\n        self.token = 1\nstate = State()"
    addon = manager.install("demo_slots", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_slots/__init__.py").write_text(
        source.replace("self.token = 1", "self.token = 1\n        self.extra = []")
    )
    assert session.reload_changed(manager).restart == ["demo_slots"]
    assert addon.state.token == 1


def test_one_instance_conflict_cancels_all_edits_then_retries(manager, tmp_path):
    source = """\
class State:
    def __init__(self): pass
    def value(self): return 'old'

states = [State(), State()]
"""
    addon = manager.install("demo_collision", source)
    session = ReloadSession(manager)
    first, second = addon.states
    second.pending = "mine"
    (tmp_path / "demo_collision/__init__.py").write_text(
        source.replace("pass", "self.pending = dict()").replace("'old'", "self.pending")
    )
    assert session.reload_changed(manager).restart == ["demo_collision"]
    assert not hasattr(first, "pending") and second.pending == "mine"
    assert first.value() == second.value() == "old"
    assert not hasattr(addon.State(), "pending")
    del second.pending
    assert session.reload_changed(manager).updated == ["demo_collision"]
    assert first.value() == second.value() == {}
    assert first.value() is not second.value()


def test_frozen_instances_cannot_be_missed_by_the_migration(manager, tmp_path, monkeypatch):
    import gc

    source = "class State:\n    def __init__(self): pass\nstate = State()"
    addon = manager.install("demo_frozen", source)
    session = ReloadSession(manager)
    (tmp_path / "demo_frozen/__init__.py").write_text(source.replace("pass", "self.extra = 1"))
    monkeypatch.setattr(gc, "get_freeze_count", lambda: 1)
    assert session.reload_changed(manager).restart == ["demo_frozen"]
    assert not hasattr(addon.state, "extra")


def test_rejected_second_constructor_does_not_change_the_first_module(manager, tmp_path):
    source = """\
class State:
    def __init__(self):
        self.running = False

state = State()
"""
    addon = manager.install("demo_batch", "from . import other\n" + source, **{"other.py": source})
    session = ReloadSession(manager)
    base = tmp_path / "demo_batch"
    safe = source.replace("self.running = False", "self.items = []\n        self.running = False")
    (base / "__init__.py").write_text("from . import other\n" + safe)
    (base / "other.py").write_text(safe.replace("self.items = []", "self.items = open('missing')"))
    assert session.reload_changed(manager).restart == ["demo_batch"]
    assert not hasattr(addon.state, "items") and not hasattr(addon.State(), "items")
    (base / "other.py").write_text(safe)
    assert session.reload_changed(manager).updated == ["demo_batch"]
    assert addon.state.items == addon.other.state.items == []


@pytest.mark.parametrize("edit", ["signature", "subclass", "shadow", "nested"])
def test_ambiguous_constructor_updates_request_restart(manager, tmp_path, edit):
    source = """\
def set(): raise AssertionError("unexpected call")

class Item:
    def __init__(self, queue=None):
        self.queue = queue

item = Item()
"""
    addon = manager.install("demo_runtime", source)
    session = ReloadSession(manager)
    updated = source.replace("self.queue = queue", "self.queue = queue\n        self.extra = []")
    if edit == "signature":
        updated = updated.replace("queue=None", "queue=None, required=True")
    elif edit == "subclass":
        derived = type("Child", (addon.Item,), {})()
        assert derived.queue is None
    elif edit == "shadow":
        updated = updated.replace("self.extra = []", "self.extra = queue()")
    elif edit == "nested":
        updated = updated.replace("self.extra = []", "self.extra = [set()]")
    (tmp_path / "demo_runtime/__init__.py").write_text(updated)
    assert session.reload_changed(manager).restart == ["demo_runtime"]
    assert not hasattr(addon.item, "extra")


class _Hook:
    def __init__(self):
        self._hooks = []

    def append(self, callback):
        self._hooks.append(callback)

    def __call__(self, value):
        for callback in self._hooks:
            callback(value)


@pytest.fixture
def gui(monkeypatch):
    hooks = SimpleNamespace(event=_Hook(), other=_Hook(), main_window_did_init=_Hook())
    monkeypatch.setattr(sys.modules["aqt"], "gui_hooks", hooks)
    return hooks


def test_add_hooks_to_live_functions_and_new_bound_methods(manager, tmp_path, gui):
    source = """\
from aqt import gui_hooks
class Worker:
    def __init__(self):
        self.events = []
    def record(self, value):
        self.events.append(value)
worker = Worker()
gui_hooks.event.append(worker.record)
"""
    addon = manager.install("demo_hooks", source)
    original = gui.event._hooks[0]
    session = ReloadSession(manager)
    path = tmp_path / "demo_hooks/__init__.py"
    path.write_text(
        source.replace(
            "worker = Worker()",
            "    def progress(self, value): self.record(value * 2)\nworker = Worker()",
        )
        + "def added(value): worker.record(value * 3)\n"
        + "gui_hooks.event.append(added)\ngui_hooks.other.append(worker.progress)\n"
    )
    assert session.reload_changed(manager).updated == ["demo_hooks"]
    assert gui.event._hooks == [original, addon.added]
    assert gui.other._hooks == [addon.worker.progress]
    assert not addon.worker.events
    gui.event(5)
    gui.other(5)
    assert addon.worker.events == [5, 15, 10]
    assert not session.reload_changed(manager).updated
    path.write_text(path.read_text().replace("value * 2", "value * 4"))
    assert session.reload_changed(manager).updated == ["demo_hooks"]
    gui.other(3)
    assert addon.worker.events == [5, 15, 10, 12]
    assert len(gui.event._hooks) == 2 and len(gui.other._hooks) == 1


@pytest.mark.parametrize(
    "bad",
    [
        "gui_hooks.other.append(wrong)",
        "gui_hooks.event.append(added)",
        "gui_hooks.other.append(lambda value: value)",
        "gui_hooks.main_window_did_init.append(added)",
        "buttons.append(added)",
        "if True: gui_hooks.other.append(added)",
    ],
)
def test_invalid_hook_edits_publish_nothing(manager, tmp_path, gui, bad):
    source = "from aqt import gui_hooks\nbuttons = []\ndef label(): return 1\n"
    addon = manager.install("demo_bad_hook", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_bad_hook/__init__.py"
    path.write_text(
        source.replace("return 1", "return 2")
        + "def added(value): pass\ndef wrong(): pass\ngui_hooks.event.append(added)\n"
        + bad
    )
    assert session.reload_changed(manager).restart == ["demo_bad_hook"]
    assert not gui.event._hooks and not gui.other._hooks and not addon.buttons
    assert not hasattr(addon, "added") and addon.label() == 1


def test_hook_append_failure_rolls_back_and_retries(manager, tmp_path, gui, monkeypatch):
    source = "from aqt import gui_hooks\ndef label(value): return 1\n"
    addon = manager.install("demo_rollback", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_rollback/__init__.py"
    path.write_text(
        source.replace("return 1", "return 2")
        + "gui_hooks.event.append(label)\ngui_hooks.other.append(label)"
    )

    def fail(callback):
        gui.other._hooks.append(callback)
        raise RuntimeError("could not register")

    with monkeypatch.context() as patch:
        patch.setattr(gui.other, "append", fail)
        assert session.reload_changed(manager).failed == ["demo_rollback"]
    assert not gui.event._hooks and not gui.other._hooks
    assert addon.label(3) == 1
    assert session.reload_changed(manager).updated == ["demo_rollback"]
    assert gui.event._hooks == gui.other._hooks == [addon.label]
    assert addon.label(3) == 2


def test_hook_only_edit_uses_registered_callback_once(manager, tmp_path, gui):
    source = "from aqt import gui_hooks\ndef record(value): return value\n"
    addon = manager.install("demo_only_hook", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_only_hook/__init__.py"
    path.write_text(source + "gui_hooks.other.append(record)")
    assert session.reload_changed(manager).updated == ["demo_only_hook"]
    assert gui.other._hooks == [addon.record]
    assert not session.reload_changed(manager).updated
    path.write_text(source)
    assert session.reload_changed(manager).updated == ["demo_only_hook"]
    assert not gui.other._hooks and not session.reload_changed(manager).updated
    path.write_text(source + "gui_hooks.other.append(record)")
    assert session.reload_changed(manager).updated == ["demo_only_hook"]
    assert gui.other._hooks == [addon.record]


def test_hook_removal_uses_identity_and_restores_order_on_failure(
    manager, tmp_path, gui, monkeypatch
):
    class Foreign:
        def __eq__(self, other):
            raise AssertionError("hook removal compared callbacks")

    first = Foreign()
    gui.event.append(first)
    source = """\
from aqt import gui_hooks
class Worker:
    def handle(self, value): pass
worker = Worker()
def keep(value): pass
def change(value): pass
"""
    remove = "gui_hooks.event.append(worker.handle)\n"
    keep = "gui_hooks.event.append(keep)\n"
    addon = manager.install("demo_detach", source + remove + keep)
    other = addon.Worker().handle
    gui.event.append(other)
    before = gui.event._hooks.copy()
    session = ReloadSession(manager)
    path = tmp_path / "demo_detach/__init__.py"
    path.write_text(source + keep + "ready = True\ngui_hooks.other.append(change)")

    def fail(callback):
        raise RuntimeError("registration failed")

    with monkeypatch.context() as patch:
        patch.setattr(gui.other, "append", fail)
        assert session.reload_changed(manager).failed == ["demo_detach"]
    assert gui.event._hooks == before and not hasattr(addon, "ready")
    assert session.reload_changed(manager).updated == ["demo_detach"]
    assert gui.event._hooks == [first, addon.keep, other]
    assert gui.other._hooks == [addon.change] and addon.ready


@pytest.mark.parametrize("problem", ["gone", "duplicate", "dispatch", "reordered", "foreign"])
def test_ambiguous_hook_removal_stays_pending(manager, tmp_path, gui, problem):
    source = "from aqt import gui_hooks\ndef record(value): pass\ndef keep(value): pass\n"
    record = "gui_hooks.event.append(record)\n"
    keep = "gui_hooks.event.append(keep)\n"
    addon = manager.install("demo_unsafe_remove", source + record + keep)
    session = ReloadSession(manager)
    path = tmp_path / "demo_unsafe_remove/__init__.py"
    path.write_text(source + keep + (record if problem == "reordered" else "") + "ready = True")
    results = []
    if problem == "gone":
        gui.event._hooks.pop(0)
    elif problem == "duplicate":
        gui.event.append(addon.record)
    elif problem == "foreign":
        addon.record = gui.event._hooks[0] = lambda value: None
    elif problem == "dispatch":
        gui.event.append(lambda value: results.append(session.reload_changed(manager)))
    before = gui.event._hooks.copy()
    if problem == "dispatch":
        gui.event(1)
    else:
        results.append(session.reload_changed(manager))
    assert results[0].restart == ["demo_unsafe_remove"]
    assert gui.event._hooks == before and not hasattr(addon, "ready")


def test_new_hook_checks_staged_defaults_not_the_old_signature(manager, tmp_path, gui):
    source = "from aqt import gui_hooks\ndef record(value, size): return value * size\n"
    addon = manager.install("demo_new_default", source)
    callback = addon.record
    session = ReloadSession(manager)
    path = tmp_path / "demo_new_default/__init__.py"
    path.write_text(source.replace("size)", "size=2)") + "gui_hooks.event.append(record)")
    assert session.reload_changed(manager).updated == ["demo_new_default"]
    assert gui.event._hooks == [callback] and callback(4) == 8
    path.write_text(path.read_text().replace("size=2", "size=3, *, offset=1"))
    assert session.reload_changed(manager).updated == ["demo_new_default"]
    assert callback(4) == 12 and gui.event._hooks == [callback]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("*args", "size=1, *args"),
        ("**kwargs", "*, flag=True, **kwargs"),
        ("value, *, flag", "value, *, flag, other"),
        ("a, b=1", "b=1, a=2"),
    ],
)
def test_signature_changes_cannot_steal_arguments(manager, tmp_path, old, new):
    source = f"def record({old}): return 1"
    addon = manager.install("demo_capture", source)
    original = addon.record.__code__
    session = ReloadSession(manager)
    (tmp_path / "demo_capture/__init__.py").write_text(f"def record({new}): return 2")
    assert session.reload_changed(manager).restart == ["demo_capture"]
    assert addon.record.__code__ is original


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("gui_hooks.event", "gui_hooks.event"),
        ("gui_hooks.event", "alias.event"),
        ("gui_hooks.event", "aqt.gui_hooks.event"),
        ("aqt.gui_hooks.event", "gui_hooks.event"),
        ("event", "gui_hooks.event"),
        ("gui_hooks.event", "gui_hooks.shared"),
    ],
)
def test_hook_order_is_preserved_across_updates(manager, tmp_path, gui, old, new):
    gui.shared = _Hook()
    gui.shared._hooks = gui.event._hooks
    source = (
        "import aqt\nfrom aqt import gui_hooks, gui_hooks as alias\nevent = gui_hooks.event\n"
        "def record(value): pass\ndef first(value): pass\n"
    )
    existing = f"{old}.append(record)"
    addon = manager.install("demo_order", source + existing)
    session = ReloadSession(manager)
    path = tmp_path / "demo_order/__init__.py"
    path.write_text(source + f"{new}.append(first)\n" + existing)
    assert session.reload_changed(manager).restart == ["demo_order"]
    assert gui.event._hooks == [addon.record]
    path.write_text(source + "alias.other.append(first)\n" + existing)
    assert session.reload_changed(manager).updated == ["demo_order"]
    assert gui.other._hooks == [addon.first]
    assert gui.event._hooks == [addon.record]


def test_new_hook_does_not_join_an_event_already_in_progress(manager, tmp_path, gui):
    source = "from aqt import gui_hooks\ndef record(value): pass\n"
    addon = manager.install("demo_busy", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_busy/__init__.py"
    path.write_text(source + "gui_hooks.event.append(record)")
    outcomes = []
    gui.event.append(lambda value: outcomes.append(session.reload_changed(manager)))
    gui.event(4)
    assert outcomes[0].restart == ["demo_busy"]
    assert len(gui.event._hooks) == 1
    assert session.reload_changed(manager).updated == ["demo_busy"]
    assert gui.event._hooks[-1] is addon.record


@pytest.fixture
def deck_browser(tmp_path, monkeypatch):
    def load(name, source):
        path = tmp_path / (name + ".py")
        path.write_text(source)
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
        return module

    monkeypatch.setattr(sys.modules["aqt"], "appVersion", "25.02.5")
    load(
        "anki.hooks",
        """\
from functools import wraps
def wrap(old, new, pos="after"):
    @wraps(old)
    def call(*args, **kwargs):
        if pos == "around":
            return new(*args, **kwargs, _old=old)
        if pos == "before":
            new(*args, **kwargs)
            return old(*args, **kwargs)
        old(*args, **kwargs)
        return new(*args, **kwargs)
    return call
""",
    )
    return load(
        "aqt.deckbrowser",
        """\
class DeckBrowser:
    def _drawButtons(self):
        self.calls.append("native")
    def show(self, value=1):
        self.calls.append(value)
    @property
    def title(self):
        raise AssertionError("descriptor executed")
""",
    ).DeckBrowser


_PANE = """\
from anki.hooks import wrap
from aqt import appVersion
from aqt.deckbrowser import DeckBrowser
_buttons_pending = False
def draw_deck_buttons(browser, *, _old):
    global _buttons_pending
    _buttons_pending = True
    browser.calls.append("patched")
    _old(browser)
"""
_GUARD = """\
if appVersion == "25.02.5":
    _draw = getattr(DeckBrowser, "_drawButtons", None)
    if getattr(_draw, "__module__", None) == "aqt.deckbrowser" and not hasattr(_draw, "__wrapped__"):
        DeckBrowser._drawButtons = wrap(_draw, draw_deck_buttons, "around")
"""


def test_version_guarded_wrapper_installs_once_and_keeps_state(manager, tmp_path, deck_browser):
    addon = manager.install("demo_pane", "events = []\nevents.append('start')\n")
    session = ReloadSession(manager)
    path = tmp_path / "demo_pane/__init__.py"
    original = deck_browser._drawButtons
    browser = deck_browser()
    browser.calls = []
    path.write_text(path.read_text() + _PANE + _GUARD)
    assert session.reload_changed(manager).updated == ["demo_pane"]
    installed = deck_browser._drawButtons
    assert installed.__wrapped__ is addon._draw is original
    assert not addon._buttons_pending
    browser._drawButtons()
    assert browser.calls == ["patched", "native"] and addon._buttons_pending
    assert not session.reload_changed(manager).updated
    path.write_text(path.read_text().replace("patched", "changed"))
    assert session.reload_changed(manager).updated == ["demo_pane"]
    assert deck_browser._drawButtons is installed and addon._buttons_pending
    browser._drawButtons()
    assert browser.calls == ["patched", "native", "changed", "native"]
    assert addon.events == ["start"]
    without = path.read_text().replace(_GUARD, "")
    path.write_text(without + "def retained(): return _draw\n")
    assert session.reload_changed(manager).restart == ["demo_pane"]
    assert deck_browser._drawButtons is installed and addon._draw is original
    path.write_text(without)
    assert session.reload_changed(manager).updated == ["demo_pane"]
    assert deck_browser._drawButtons is original and not hasattr(addon, "_draw")


def test_wrapper_and_hook_changes_roll_back_together(
    manager, tmp_path, deck_browser, gui, monkeypatch
):
    source = "from aqt import gui_hooks\ndef record(value): pass\n"
    addon = manager.install("demo_atomic", source + "gui_hooks.event.append(record)\n")
    session = ReloadSession(manager)
    path = tmp_path / "demo_atomic/__init__.py"
    path.write_text(source + _PANE + _GUARD + "gui_hooks.other.append(record)\n")
    native = deck_browser._drawButtons

    def fail(callback):
        raise RuntimeError("unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(gui.other, "append", fail)
        assert session.reload_changed(manager).failed == ["demo_atomic"]
    assert deck_browser._drawButtons is native
    assert gui.event._hooks == [addon.record] and not gui.other._hooks
    assert not hasattr(addon, "_draw") and not hasattr(addon, "_buttons_pending")
    assert session.reload_changed(manager).updated == ["demo_atomic"]
    assert not gui.event._hooks and gui.other._hooks == [addon.record]
    assert deck_browser._drawButtons.__wrapped__ is native


def test_cannot_uninstall_a_capture_used_by_a_sibling(manager, tmp_path, deck_browser):
    source = _PANE + "from . import display\n"
    addon = manager.install("demo_capture_user", source, **{"display.py": "def show(): pass\n"})
    session = ReloadSession(manager)
    path = tmp_path / "demo_capture_user/__init__.py"
    path.write_text(source + _GUARD)
    assert session.reload_changed(manager).updated == ["demo_capture_user"]
    active = deck_browser._drawButtons
    sibling = path.with_name("display.py")
    sibling.write_text("import demo_capture_user as pane\ndef show(): return pane._draw\n")
    assert session.reload_changed(manager).updated == ["demo_capture_user"]
    path.write_text(source)
    assert session.reload_changed(manager).restart == ["demo_capture_user"]
    assert deck_browser._drawButtons is active and addon.display.show() is active.__wrapped__


@pytest.mark.parametrize("mode", ["before", "after", "replace"])
def test_only_undo_our_own_method_assignment(manager, tmp_path, deck_browser, mode):
    source = """\
from aqt.deckbrowser import DeckBrowser
from anki.hooks import wrap
def render(self, value=1):
    self.calls.append(value * 10)
"""
    addon = manager.install("demo_method", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_method/__init__.py"
    original = deck_browser.show
    browser = deck_browser()
    browser.calls = []
    expr = "render" if mode == "replace" else f"wrap(DeckBrowser.show, render, '{mode}')"
    path.write_text(source + "DeckBrowser.show = " + expr)
    assert session.reload_changed(manager).updated == ["demo_method"]
    browser.show(value=3)
    assert browser.calls == {"before": [30, 3], "after": [3, 30], "replace": [30]}[mode]
    installed = deck_browser.show
    path.write_text(source)
    foreign = deck_browser.show = lambda self: None
    assert session.reload_changed(manager).restart == ["demo_method"]
    assert deck_browser.show is foreign
    deck_browser.show = installed
    assert session.reload_changed(manager).updated == ["demo_method"]
    assert deck_browser.show is original and addon.render is not original


@pytest.mark.parametrize(
    "problem",
    ["foreign", "wrapped", "version", "guard", "method", "signature", "no_old", "alias", "twice"],
)
def test_unsafe_wrapper_never_publishes_state_or_hooks(
    manager, tmp_path, deck_browser, gui, problem
):
    source = "from aqt import gui_hooks\ndef record(value): pass\ngui_hooks.event.append(record)\n"
    addon = manager.install("demo_protected", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_protected/__init__.py"
    update = source.split("gui_hooks.event")[0] + _PANE + _GUARD
    if problem == "foreign":
        deck_browser._drawButtons = lambda self: None
    elif problem == "wrapped":
        deck_browser._drawButtons.__wrapped__ = lambda self: None
    elif problem == "version":
        update = update.replace("25.02.5", "25.02.4")
    elif problem == "guard":
        update = update.replace("not hasattr", "hasattr")
    elif problem == "method":
        update = update.replace("_drawButtons", "title")
    elif problem == "signature":
        update = update.replace("browser, *", "browser, required, *")
    elif problem == "no_old":
        update = update.replace(", *, _old", "")
    elif problem == "alias":
        addon._draw = object()
    else:
        update += (
            'DeckBrowser._drawButtons = wrap(DeckBrowser._drawButtons, draw_deck_buttons, "around")'
        )
    path.write_text(update)
    before = deck_browser._drawButtons
    assert session.reload_changed(manager).restart == ["demo_protected"]
    assert deck_browser._drawButtons is before and gui.event._hooks == [addon.record]
    assert not hasattr(addon, "_buttons_pending") and not hasattr(addon, "draw_deck_buttons")


def test_method_default_does_not_capture_shadowed_module_constant(manager, tmp_path):
    source = "LIMIT = 1\nclass View:\n    LIMIT = 3\n    def render(self): return 1"
    addon = manager.install("demo_class_default", source)
    session = ReloadSession(manager)
    path = tmp_path / "demo_class_default/__init__.py"
    path.write_text(source.replace("self)", "self, n=LIMIT)").replace("return 1", "return n"))
    assert session.reload_changed(manager).restart == ["demo_class_default"]
    assert addon.View().render() == 1


def test_dataclass_update_preserves_instances_aliases_and_generated_methods(manager, tmp_path):
    from dataclasses import asdict, fields, replace
    from inspect import signature

    source = """\
from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class Scan:
    folder: str
    files: dict[str, str] = field(default_factory=dict)
    skipped: int = 0
"""
    addon = manager.install(
        "demo_records",
        "from .scan import Scan\nactive = Scan('old')",
        **{"scan.py": source},
    )
    cls = addon.Scan
    first, second = addon.active, cls("other", skipped=7)
    files = first.files
    files["a"] = "old"
    session = ReloadSession(manager)
    path = tmp_path / "demo_records/scan.py"
    edited = source.replace("skipped: int = 0", "skipped: int = 2") + """\
    missing: set[str] = field(default_factory=set)
    duplicates: dict[str, str] = field(default_factory=dict)
    ready: bool = False
"""
    path.write_text(edited)
    assert session.reload_changed(manager).updated == ["demo_records"]
    assert cls is addon.Scan is addon.scan.Scan is type(first) is type(second)
    assert first.files is files and first.skipped == 0 and second.skipped == 7
    assert first.missing is not second.missing and first.duplicates is not second.duplicates
    first.missing.add("b")
    first.duplicates["c"] = "a"
    fresh = cls("new")
    assert fresh.skipped == 2 and not fresh.missing and not second.duplicates
    assert asdict(first)["duplicates"] == {"c": "a"}
    assert "missing={'b'}" in repr(first)
    assert replace(first) == first and replace(first, ready=True) != first
    names = ("folder", "files", "skipped", "missing", "duplicates", "ready")
    assert tuple(signature(cls).parameters) == tuple(f.name for f in fields(cls)) == names
    assert getattr(cls, "__match_args__", names) == names
    assert cls.__annotations__["duplicates"] == "dict[str, str]"
    assert not session.reload_changed(manager).updated
    path.write_text(
        edited.replace("ready: bool = False", "ready: bool = True") + "    size: int = 4\n"
    )
    assert session.reload_changed(manager).updated == ["demo_records"]
    assert first.missing == {"b"} and first.size == 4 and not first.ready
    assert cls("latest").ready is True


def test_reorder_insert_and_remove_fields_by_name_across_syncs(manager, tmp_path):
    from dataclasses import asdict, fields, replace
    from inspect import signature

    source = """\
from dataclasses import dataclass, field
@dataclass
class Item:
    name: str
    size: int = 1
    tags: list = field(default_factory=list)
    old: bool = False
    def display(self): return self.name, self.old
def make(): return Item('sample', size=3)
"""
    addon = manager.install("demo_order", source)
    item = addon.make()
    cls, display, tags = addon.Item, item.display, item.tags
    tags.append("kept")
    session = ReloadSession(manager)
    path = tmp_path / "demo_order/__init__.py"
    updated = (
        source.replace("    size: int = 1\n", "")
        .replace(
            "old: bool = False", "notes: dict = field(default_factory=dict)\n    size: int = 9"
        )
        .replace("self.old", "self.size")
    )
    path.write_text(updated)
    assert session.reload_changed(manager).updated == ["demo_order"]
    assert type(item) is cls is addon.Item and display() == ("sample", 3)
    assert item.tags is tags and item.notes is not addon.make().notes
    assert not hasattr(item, "old") and not hasattr(cls, "old")
    assert asdict(item) == {"name": "sample", "tags": ["kept"], "notes": {}, "size": 3}
    names = ("name", "tags", "notes", "size")
    assert tuple(cls.__annotations__) == tuple(f.name for f in fields(cls)) == names
    assert tuple(signature(cls).parameters) == getattr(cls, "__match_args__", names) == names
    assert cls("another").size == 9 and replace(item) == item
    path.write_text(updated.replace("    notes: dict = field(default_factory=dict)\n", ""))
    assert session.reload_changed(manager).updated == ["demo_order"]
    assert not hasattr(item, "notes") and item.tags is tags
    assert not session.reload_changed(manager).updated


def test_reordered_record_can_use_a_new_sibling_helper(manager, tmp_path):
    source = """\
from dataclasses import dataclass
@dataclass
class Item:
    name: str
    count: int
def label(item): return item.name
"""
    addon = manager.install("demo_record_helper", source)
    item = addon.Item("saved", 7)
    label = addon.label
    session = ReloadSession(manager)
    root = tmp_path / "demo_record_helper"
    helper = root / "helper.py"
    helper.write_text("from . import Item\ndef render(item): return Item(item.name, item.count)\n")
    (root / "__init__.py").write_text(
        "from .helper import render\n"
        + source.replace("name: str\n    count: int", "count: int\n    name: str").replace(
            "return item.name", "return render(item)"
        )
    )
    assert session.reload_changed(manager).restart == ["demo_record_helper"]
    assert label(item) == "saved" and not hasattr(addon, "helper")
    helper.write_text("def render(item): return str(item.count) + item.name\n")
    assert session.reload_changed(manager).updated == ["demo_record_helper"]
    assert label(item) == "7saved" and label(addon.Item(4, "fresh")) == "4fresh"


def test_inherited_fields_refresh_unchanged_modules_and_live_descendants(manager, tmp_path):
    from dataclasses import asdict, fields
    from inspect import signature

    base = """\
from __future__ import annotations
from dataclasses import dataclass, field
@dataclass
class Scan:
    folder: str
    notes: int = 0
"""
    child = """\
from dataclasses import dataclass, field
from .base import Scan as Parent
events = []
def plan():
    events.append("created")
    return []
@dataclass
class Unused(Parent):
    "Unreferenced files."
    changes: list = field(default_factory=plan)
@dataclass
class Detailed(Unused):
    count: int = 1
"""
    addon = manager.install(
        "demo_family",
        "from .child import Unused, Detailed\nfrom .base import Scan\n"
        "def build() -> Detailed: return Detailed('f', notes=8, count=4)\n",
        **{"base.py": base, "child.py": child},
    )
    parent, child_cls = addon.Scan, addon.Unused
    first, second, third = parent("a"), child_cls("b", notes=1), addon.build()
    third.changes.append("saved")
    session = ReloadSession(manager)
    path = tmp_path / "demo_family/base.py"
    updated = base.replace(
        "notes: int = 0", "seen: set = field(default_factory=set)\n    notes: int = 2"
    )
    path.write_text(updated)
    assert session.reload_changed(manager).updated == ["demo_family"]
    assert addon.child.events == ["created", "created"]
    assert type(first) is parent is addon.child.Parent
    assert type(second) is child_cls and isinstance(third, parent)
    assert child_cls.__doc__ == "Unreferenced files."
    assert first.seen is not second.seen and third.seen is not second.seen
    assert (first.notes, second.notes, third.notes) == (0, 1, 8)
    assert third.changes == ["saved"] and third.count == 4
    assert fields(parent)[1] is fields(child_cls)[1] is fields(third)[1]
    assert list(signature(addon.Detailed).parameters) == [
        "folder",
        "seen",
        "notes",
        "changes",
        "count",
    ]
    assert child_cls("new").notes == 2 and addon.build().changes == []
    assert list(child_cls.__annotations__) == ["changes"] and "notes" not in vars(child_cls)
    path.write_text(base)
    assert session.reload_changed(manager).updated == ["demo_family"]
    assert not any(hasattr(obj, "seen") for obj in (first, second, third))
    assert asdict(third) == {"folder": "f", "notes": 8, "changes": ["saved"], "count": 4}


def test_switch_between_compatible_data_parents_is_reversible(manager, tmp_path, gui):
    from dataclasses import fields

    source = """\
from dataclasses import dataclass
from aqt import gui_hooks
@dataclass
class First:
    count: int = 1
@dataclass
class Second:
    count: int = 2
@dataclass
class Result(First):
    total: int = 3
def report(value): return value.total
"""
    addon = manager.install("demo_parent", source)
    cls = addon.Result
    item = cls()
    session = ReloadSession(manager)
    path = tmp_path / "demo_parent/__init__.py"
    updated = source.replace("Result(First)", "Result(Second)").replace(
        "total: int = 3", "total: int = 4\n    extra: int = 5"
    )
    path.write_text(updated + "gui_hooks.main_window_did_init.append(report)\n")
    assert session.reload_changed(manager).restart == ["demo_parent"]
    assert cls.__base__ is addon.First and not hasattr(item, "extra")
    path.write_text(updated)
    assert session.reload_changed(manager).updated == ["demo_parent"]
    assert type(item) is cls is addon.Result
    assert isinstance(item, addon.Second) and not isinstance(item, addon.First)
    assert fields(cls)[0] is fields(addon.Second)[0]
    assert vars(item) == {"count": 1, "total": 3, "extra": 5}
    assert vars(cls()) == {"count": 2, "total": 4, "extra": 5}
    path.write_text(updated.replace("Result(Second)", "Result(First)"))
    assert session.reload_changed(manager).updated == ["demo_parent"]
    assert cls.__base__ is addon.First and cls().count == 1


@pytest.mark.parametrize(
    "consumer",
    [
        "Alias(1, 2)",
        "Alias(*args)",
        "Alias(**kwargs)",
        "Alias(obsolete=2)",
        "partial(Alias, 1, 2)",
        "item.obsolete",
        "getattr(item, 'obsolete')",
        "getattr(item, key)",
        "replace(item, obsolete=2)",
        "type(item)(1, 2)",
        "astuple(item)",
    ],
)
def test_ambiguous_consumers_in_unchanged_modules_defer_the_entire_edit(
    manager, tmp_path, consumer
):
    source = """\
from dataclasses import dataclass
@dataclass
class Item:
    first: int = 1
    obsolete: int = 2
    last: int = 3
def label(): return 'old'
"""
    addon = manager.install(
        "demo_consumers",
        "from .data import Item as Alias, label\n"
        f"def consume(item, key, *args, **kwargs): return {consumer}\n",
        **{"data.py": source},
    )
    item = addon.Alias()
    session = ReloadSession(manager)
    path = tmp_path / "demo_consumers/data.py"
    path.write_text(source.replace("    obsolete: int = 2\n", "").replace("old", "new"))
    assert session.reload_changed(manager).restart == ["demo_consumers"]
    assert item.obsolete == 2 and addon.label() == "old"


def test_aliased_replace_defers_removed_keywords_but_accepts_retained_ones(manager, tmp_path):
    source = """\
from dataclasses import dataclass
@dataclass
class Item:
    size: int = 1
    old: int = 0
"""
    consumer = """\
from .data import Item
from dataclasses import replace as clone
def duplicate(item): return clone(item, old=2)
"""
    addon = manager.install("demo_clone", consumer, **{"data.py": source})
    item = addon.Item()
    session = ReloadSession(manager)
    root = tmp_path / "demo_clone"
    (root / "data.py").write_text(source.replace("    old: int = 0\n", ""))
    assert session.reload_changed(manager).restart == ["demo_clone"]
    assert addon.duplicate(item).old == 2 and item.old == 0
    (root / "__init__.py").write_text(consumer.replace("old=2", "size=2"))
    assert session.reload_changed(manager).updated == ["demo_clone"]
    assert addon.duplicate(item).size == 2 and not hasattr(item, "old")


@pytest.mark.parametrize("method", ["__init__", "__eq__", "__repr__"])
def test_saved_generated_functions_defer_removal_until_released(manager, tmp_path, method):
    source = """\
from dataclasses import dataclass
@dataclass
class Item:
    size: int = 1
    old: int = 0
"""
    addon = manager.install("demo_saved_method", source)
    item = addon.Item()
    callbacks = [getattr(addon.Item, method)]
    session = ReloadSession(manager)
    path = tmp_path / "demo_saved_method/__init__.py"
    path.write_text(source.replace("    old: int = 0\n", ""))
    assert session.reload_changed(manager).restart == ["demo_saved_method"]
    assert item.old == 0 and callbacks[0] is getattr(addon.Item, method)
    if method == "__repr__":
        assert "old=0" in callbacks[0](item)
    callbacks.clear()
    assert session.reload_changed(manager).updated == ["demo_saved_method"]
    assert not hasattr(item, "old")


def test_live_data_and_retained_positional_calls_block_removal_until_safe(manager, tmp_path):
    from functools import partial

    source = """\
from dataclasses import dataclass, field
@dataclass
class Base:
    name: str
    unused: list = field(default_factory=list)
@dataclass
class Child(Base):
    size: int = 4
"""
    addon = manager.install("demo_discard", source)
    first, second = addon.Base("a"), addon.Child("b")
    second.unused.append("keep")
    session = ReloadSession(manager)
    path = tmp_path / "demo_discard/__init__.py"
    path.write_text(source.replace("    unused: list = field(default_factory=list)\n", ""))
    assert session.reload_changed(manager).restart == ["demo_discard"]
    assert first.unused == [] and second.unused == ["keep"]
    second.unused.clear()
    later = partial(addon.Child, "c", ["queued"])
    assert not session.reload_changed(manager).updated
    assert later().unused == ["queued"] and hasattr(first, "unused")
    del later
    assert session.reload_changed(manager).updated == ["demo_discard"]
    assert not hasattr(first, "unused") and not hasattr(second, "unused")


@pytest.mark.parametrize(
    "other",
    [
        "value: str = 'different'",
        "value: int",
        "renamed: int = 1",
        "value: int = 2\n    def extra(self): return 2",
        "value: int = 2\n    def __init_subclass__(cls): events.append(1)",
    ],
)
def test_incompatible_parent_switch_keeps_original_class(manager, tmp_path, other):
    source = f"""\
from dataclasses import dataclass
events = []
@dataclass
class Base:
    value: int = 1
@dataclass
class Other:
    {other}
@dataclass
class Child(Base):
    extra_value: int = 3
"""
    addon = manager.install("demo_incompatible", source)
    item = addon.Child()
    session = ReloadSession(manager)
    (tmp_path / "demo_incompatible/__init__.py").write_text(
        source.replace("Child(Base)", "Child(Other)")
    )
    assert session.reload_changed(manager).restart == ["demo_incompatible"]
    assert type(item).__base__ is addon.Base and item.value == 1 and not addon.events


@pytest.mark.parametrize(
    "reason", ["shared_state", "other_addon", "external_module", "bound_callback", "override"]
)
def test_unsafe_removal_preserves_methods_and_every_live_instance(manager, tmp_path, reason):
    source = """\
from dataclasses import dataclass
@dataclass
class Item:
    size: int = 1
    old: int = 0
def display(item): return item.old
"""
    addon = manager.install("demo_shared", source)
    first, second = addon.Item(), addon.Item()
    if reason == "shared_state":
        first.__dict__ = second.__dict__
    elif reason == "other_addon":
        manager.install(
            "demo_external", "from demo_shared import Item\ndef make(): return Item(2, 3)\n"
        )
    elif reason == "external_module":
        manager.install(
            "demo_external", "import demo_shared as api\ndef make(): return api.Item(2, 3)\n"
        )
    elif reason == "bound_callback":
        callback = first.__repr__
    else:
        first.old = 5
    session = ReloadSession(manager)
    path = tmp_path / "demo_shared/__init__.py"
    path.write_text(source.replace("    old: int = 0\n", "").replace("item.old", "item.size"))
    assert session.reload_changed(manager).restart == ["demo_shared"]
    assert addon.display(second) == 0 and first.old == (5 if reason == "override" else 0)
    if reason == "bound_callback":
        assert "old=0" in callback()


@pytest.mark.parametrize("edit", ["override", "new_method", "slots", "external", "required"])
def test_unsafe_inherited_layout_stays_pending(manager, tmp_path, edit):
    source = """\
from dataclasses import dataclass
@dataclass
class Parent:
    name: str
@dataclass
class Child(Parent):
    size: int = 2
"""
    if edit == "override":
        source += "    name: str = 'child'\n"
    elif edit == "slots":
        source += "    __slots__ = ('extra_slot',)\n"
    elif edit == "required":
        source = source.replace("size: int = 2", "size: int")
    addon = manager.install("demo_unsafe_family", source)
    if edit == "external":
        manager.install(
            "demo_foreign",
            "from demo_unsafe_family import *\n@dataclass\nclass Foreign(Parent): pass\n",
        )
    first, second = addon.Parent("a"), addon.Child("b", 8)
    session = ReloadSession(manager)
    updated = source.replace("    name: str\n", "    name: str\n    added: int = 1\n")
    if edit == "new_method":
        updated += "    def added(self): return 1\n"
    (tmp_path / "demo_unsafe_family/__init__.py").write_text(updated)
    assert session.reload_changed(manager).restart == ["demo_unsafe_family"]
    assert not hasattr(first, "added") and not hasattr(second, "added")


def test_staging_descendants_never_invokes_a_custom_default(manager, tmp_path):
    source = """\
from dataclasses import dataclass
events = []
class Default:
    def __repr__(self):
        events.append("called")
        return "default"
@dataclass
class Parent:
    size: int = 1
@dataclass
class Child(Parent):
    other: object = Default()
"""
    addon = manager.install("demo_defaults", source)
    item = addon.Child()
    addon.events.clear()
    session = ReloadSession(manager)
    path = tmp_path / "demo_defaults/__init__.py"
    path.write_text(source.replace("size: int = 1", "size: int = 1\n    extra: int = 3"))
    assert session.reload_changed(manager).restart == ["demo_defaults"]
    assert not addon.events and not hasattr(item, "extra")


def test_dataclass_edit_preserves_bound_methods_and_plain_annotations(manager, tmp_path):
    from dataclasses import fields

    source = """\
import dataclasses as dc

@dc.dataclass()
class Result:
    total: int = 0

    def display(self):
        return str(self.total)
"""
    addon = manager.install("demo_record_method", source)
    item = addon.Result(8)
    display = item.display
    session = ReloadSession(manager)
    source = source.replace(
        "total: int = 0", "total: int = 0\n    labels: list[str] = dc.field(default_factory=list)"
    ).replace("str(self.total)", "str(self.total) + ','.join(self.labels)")
    (tmp_path / "demo_record_method/__init__.py").write_text(source)
    assert session.reload_changed(manager).updated == ["demo_record_method"]
    item.labels.append("a")
    assert display() == "8a" and addon.Result().display() == "0"
    assert fields(addon.Result)[1].type == list[str]


def test_add_dataclasses_with_callbacks_without_replaying_startup(manager, tmp_path):
    from dataclasses import FrozenInstanceError, asdict

    source = "events = []\nevents.append('start')\ndef build(): return None\n"
    addon = manager.install("demo_new_record", source)
    build = addon.build
    session = ReloadSession(manager)
    updated = """\
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Key:
    name: str

@dataclass
class Result:
    count: int
    items: list = field(default_factory=list)

"""
    path = tmp_path / "demo_new_record/__init__.py"
    path.write_text(updated + source.replace("return None", "return Key('new'), Result(2)"))
    assert session.reload_changed(manager).updated == ["demo_new_record"]
    key, record = build()
    assert key == addon.Key("new")
    with pytest.raises(FrozenInstanceError):
        key.name = "changed"
    assert asdict(record) == {"count": 2, "items": []}
    assert type(record).__module__ == addon.__name__
    assert addon.events == ["start"]
    path.write_text(
        path.read_text().replace(
            "items: list = field(default_factory=list)",
            "items: list = field(default_factory=list)\n    size: int = 1",
        )
    )
    assert session.reload_changed(manager).updated == ["demo_new_record"]
    assert record.size == 1 and not session.reload_changed(manager).updated


def test_dataclass_conflict_rolls_back_all_objects_callbacks_and_hooks(manager, tmp_path, gui):
    from dataclasses import fields

    source = """\
from dataclasses import dataclass
from aqt import gui_hooks
@dataclass
class Item:
    name: str

def report(value): return value.name
"""
    addon = manager.install("demo_record_rollback", source)
    old = addon.Item("old")
    conflict = addon.Item("other")
    conflict.labels = ["mine"]
    session = ReloadSession(manager)
    updated = (
        source.replace("import dataclass", "import dataclass, field")
        .replace("name: str", "name: str\n    labels: list = field(default_factory=list)")
        .replace("value.name", "value.labels")
        + "gui_hooks.event.append(report)"
    )
    path = tmp_path / "demo_record_rollback/__init__.py"
    path.write_text(updated)
    assert session.reload_changed(manager).restart == ["demo_record_rollback"]
    assert [f.name for f in fields(addon.Item)] == ["name"]
    assert not gui.event._hooks and not hasattr(old, "labels")
    assert addon.report(old) == "old" and conflict.labels == ["mine"]
    del conflict.labels
    assert session.reload_changed(manager).updated == ["demo_record_rollback"]
    assert addon.report(old) == [] and old.labels is not conflict.labels
    assert gui.event._hooks == [addon.report]


@pytest.mark.parametrize(
    "edit",
    [
        "a: int\n    b: int = 2\n    extra: int",
        "a: int",
        "a: int\n    extra: int = 3\n    b: int = 2",
        "a: int\n    b: int",
        "a: str\n    b: int = 2",
        "a: int\n    b: int = 2\n    c: list = field(default_factory=make)",
        "a: int\n    b: int = 2\n    c: int = make()",
        "a: int\n    b: int = 2\n    c: int = field(default_factory=lambda: make())",
        "a: int\n    b: int = 2\n    c: list = []",
        "a: int\n    b: int = 2\n    c: int = 3\n    def __post_init__(self): make()",
    ],
)
def test_unsafe_record_changes_do_not_publish_or_execute(manager, tmp_path, edit):
    source = """\
from dataclasses import dataclass, field
events = []
def make():
    events.append("ran")
    return []
@dataclass
class Item:
    a: int
    b: int = 2
def make_item(): return Item(1, 2)
def report(): return "old"
"""
    addon = manager.install("demo_record_guard", source)
    item = addon.Item(1)
    session = ReloadSession(manager)
    path = tmp_path / "demo_record_guard/__init__.py"
    path.write_text(source.replace("a: int\n    b: int = 2", edit).replace("old", "new"))
    assert session.reload_changed(manager).restart == ["demo_record_guard"]
    assert addon.events == [] and addon.report() == "old"
    assert vars(item) == {"a": 1, "b": 2}
    assert not session.reload_changed(manager).restart


@pytest.mark.parametrize("kind", ["frozen", "subclass", "custom", "slots", "factory"])
def test_special_dataclass_layouts_stay_pending(manager, tmp_path, kind):
    source = """\
from dataclasses import dataclass, field
@dataclass
class Item:
    value: int = 0
"""
    if kind == "frozen":
        source = source.replace("@dataclass", "@dataclass(frozen=True)")
    elif kind == "subclass":
        source += "class Derived(Item): pass\n"
    elif kind == "custom":
        source += "    def __init__(self): self.value = 1\n"
    elif kind == "slots":
        if sys.version_info >= (3, 10):
            source = source.replace("@dataclass", "@dataclass(slots=True)")
        else:
            source = source.replace("class Item:", "class Item:\n    __slots__ = ('__dict__',)")
    elif kind == "factory":
        source = source.replace("value: int = 0", "value: int = field(default=0, init=False)")
    addon = manager.install("demo_special", source)
    item = addon.Item()
    session = ReloadSession(manager)
    path = tmp_path / "demo_special/__init__.py"
    updated = source.replace("    value: int = field(default=0, init=False)", "    value: int = 0")
    path.write_text(updated.replace("    value: int = 0", "    value: int = 0\n    extra: int = 3"))
    assert session.reload_changed(manager).restart == ["demo_special"]
    assert not hasattr(item, "extra")


def test_dataclass_update_does_not_overwrite_runtime_class_state(manager, tmp_path):
    source = "from dataclasses import dataclass\n@dataclass\nclass State:\n    value: int = 1\n"
    addon = manager.install("demo_record_state", source)
    session = ReloadSession(manager)
    addon.State.value = 9
    path = tmp_path / "demo_record_state/__init__.py"
    path.write_text(source + "    revision: int = 2\n")
    assert session.reload_changed(manager).restart == ["demo_record_state"]
    assert addon.State.value == 9 and not hasattr(addon.State, "revision")


@pytest.mark.parametrize(
    ("extra_import", "declaration"),
    [
        ("from typing import ClassVar as Shared", "count: Shared[int] = 1"),
        ("from dataclasses import InitVar as Input", "input: Input[int] = 2"),
        ("", "data: int = 2\n    def data(self): return 3"),
    ],
)
def test_special_fields_do_not_become_ordinary_instance_data(
    manager, tmp_path, extra_import, declaration
):
    source = """\
from __future__ import annotations
from dataclasses import dataclass
@dataclass
class Item:
    value: int = 1
"""
    addon = manager.install("demo_record_kind", source)
    item = addon.Item()
    session = ReloadSession(manager)
    path = tmp_path / "demo_record_kind/__init__.py"
    path.write_text(
        source.replace("@dataclass", extra_import + "\n@dataclass") + "    " + declaration + "\n"
    )
    assert session.reload_changed(manager).restart == ["demo_record_kind"]
    assert vars(item) == {"value": 1}


@pytest.mark.parametrize(
    ("extra_import", "annotation"),
    [
        ("from typing import ClassVar as Shared", "Shared[int]"),
        ("from dataclasses import InitVar as Input", "Input[int]"),
        ("import typing as t", "t.ClassVar[int]"),
    ],
)
def test_quoted_dataclass_markers_stay_out_of_live_instances(
    manager, tmp_path, extra_import, annotation
):
    from dataclasses import fields
    from inspect import signature

    source = "from dataclasses import dataclass\n@dataclass\nclass Item:\n    value: int = 1\n"
    addon = manager.install("demo_quoted", source)
    item = addon.Item()
    session = ReloadSession(manager)
    path = tmp_path / "demo_quoted/__init__.py"
    path.write_text(extra_import + "\n" + source + f'    count: "{annotation}" = 2\n')
    assert session.reload_changed(manager).restart == ["demo_quoted"]
    assert not hasattr(item, "count")
    assert [f.name for f in fields(addon.Item)] == ["value"]
    assert list(signature(addon.Item).parameters) == ["value"]
    path.write_text(source + '    parent: "Item" = None\n')
    assert session.reload_changed(manager).updated == ["demo_quoted"]
    assert item.parent is None and fields(addon.Item)[1].type == "Item"


@pytest.mark.parametrize(
    "shadow",
    [
        "def list(): return ['custom']\n",
        "class Other:\n    pass\nlist = Other\n",
    ],
)
def test_record_factory_must_not_assume_shadowed_list_is_builtin(manager, tmp_path, shadow):
    source = (
        "from dataclasses import dataclass, field\n@dataclass\nclass Item:\n    value: int = 0\n"
    )
    addon = manager.install("demo_record_factory", source)
    item = addon.Item()
    session = ReloadSession(manager)
    path = tmp_path / "demo_record_factory/__init__.py"
    path.write_text(shadow + source + "    items: list = field(default_factory=list)\n")
    assert session.reload_changed(manager).restart == ["demo_record_factory"]
    assert not hasattr(item, "items")
