"""Exercise a manual Sync across the Broken Media Cleanup parser transition."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import aqt
import pytest

from sync_addon_reload.reload import ReloadSession

PACKAGE = "broken_media_cleanup"
SOURCE = Path(__file__).resolve().parents[2] / PACKAGE


@pytest.fixture
def media(tmp_path, monkeypatch):
    directory = tmp_path / PACKAGE
    directory.mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    hooks = Mock()
    monkeypatch.setattr(aqt, "gui_hooks", hooks)
    meta = SimpleNamespace(dir_name=PACKAGE, enabled=True, compatible=lambda: True)
    manager = SimpleNamespace(addonsFolder=lambda: str(tmp_path), all_addon_meta=lambda: [meta])
    for name in list(sys.modules):
        if name.partition(".")[0] == PACKAGE:
            monkeypatch.delitem(sys.modules, name)
    for path in SOURCE.glob("*.py"):
        if path.name != "empty_markup.py":
            (directory / path.name).write_bytes(path.read_bytes())
    entry = directory / "__init__.py"
    old = entry.read_text().replace(
        "from dataclasses import dataclass, field", "from dataclasses import dataclass"
    )
    old = old.replace("ReferenceScan, find_references", "find_missing").replace(
        "refs: ReferenceScan = field(default_factory=ReferenceScan)", "missing: dict[int, set[str]]"
    )
    entry.write_text(old)
    (directory / "references.py").write_text("""\
from html.parser import HTMLParser
class _References(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.text = text
    def render(self): return self.text
def remove_references(text, names): return _References(text).render()
def redirect_references(text, redirects): return text, {}
""")
    (directory / "missing_media.py").write_text("def find_missing(): return {}\n")
    (directory / "notes.py").write_text("def clean_collection(): return None\n")
    try:
        addon = importlib.import_module(PACKAGE)
        session = ReloadSession(manager)
        before = list(hooks.mock_calls)
        for path in SOURCE.glob("*.py"):
            (directory / path.name).write_bytes(path.read_bytes())
        yield addon, directory, lambda: session.reload_changed(manager)
        assert hooks.mock_calls == before
    finally:
        for name in list(sys.modules):
            if name.partition(".")[0] == PACKAGE:
                sys.modules.pop(name)


def test_media_parser_and_scanner_upgrade_together_without_repeating_startup(media, tmp_path):
    addon, directory, sync = media
    cleanup = addon.coordinator
    cleanup.last = "saved report"
    close = cleanup.profile_closed
    old = addon.references._References("old")
    assert sync().updated == [PACKAGE]
    assert addon.coordinator is cleanup and cleanup.last == "saved report"
    assert old.render() == "old"
    assert addon.Inventory().refs.missing == {}
    assert addon.clean_collection is addon.notes.clean_collection
    assert addon.references.redirect_references is addon.duplicates.redirect_references
    assert addon.missing_media.remove_references is addon.references.remove_references
    assert addon.notes.remove_references("<div>[sound:x.mp3]</div>", {"x.mp3"}) == ""
    (tmp_path / "x.mp3").write_bytes(b"audio")
    assert addon.references.remove_duplicate_references("[sound:x.mp3][sound:x.mp3]", tmp_path) == (
        "[sound:x.mp3]",
        1,
    )
    assert not sync().updated
    close()
    assert cleanup.last == ""


def test_second_parser_revision_refreshes_factory_and_keeps_earlier_parser_usable(media):
    addon, directory, sync = media
    assert sync().updated == [PACKAGE]
    parser = addon.references._References("[sound:x]", {"x"})
    path = directory / "references.py"
    path.write_text(path.read_text().replace('return self.field', 'return "updated:" + self.field'))
    assert sync().updated == [PACKAGE]
    assert addon.Inventory().refs.__class__ is addon.missing_media.ReferenceScan
    assert addon.notes.remove_references("[sound:y]", {"x"}) == "updated:[sound:y]"
    assert parser.render() == ""


def test_function_only_edit_keeps_live_parser_exports(media):
    addon, directory, sync = media
    assert sync().updated == [PACKAGE]
    remove = addon.references.remove_references
    path = directory / "references.py"
    path.write_text(
        path.read_text().replace("return _References(field,", 'return "new:" + _References(field,')
    )
    assert sync().updated == [PACKAGE]
    assert remove is addon.references.remove_references
    assert remove("[sound:x]", {"x"}) == "new:"


def test_cleanup_in_progress_waits_for_a_later_manual_sync(media, monkeypatch):
    import sync_addon_reload

    addon, _, sync = media
    worker = addon.coordinator.running = Mock()
    original = addon.references
    result = sync()
    assert not result.restart and not result.updated and result.busy == [PACKAGE]
    tip = Mock()
    monkeypatch.setattr(sync_addon_reload, "tooltip", tip)
    sync_addon_reload._notify(result)
    assert "次の手動同期" in tip.call_args.args[0] and "起動" not in tip.call_args.args[0]
    assert not worker.mock_calls
    addon.coordinator.running = None
    assert addon.references is original
    assert sync().updated == [PACKAGE]


@pytest.mark.parametrize(
    "problem",
    [
        "import",
        "hooks",
        "class_body",
        "shadow",
        "subclass",
        "signature",
        "parser",
        "callback",
        "abstract",
        "factory",
    ],
)
def test_unsafe_parser_update_leaves_no_partial_imports_and_can_retry(media, problem):
    addon, directory, sync = media
    before = {k: v for k, v in sys.modules.items() if k.partition(".")[0] == PACKAGE}
    old = addon.Inventory
    path = directory / "references.py"
    original = path.read_text()
    if problem == "import":
        source = original.replace("def remove_references(", "def renamed(")
    elif problem == "hooks":
        source = (
            original
            + "\nfrom aqt import gui_hooks\ngui_hooks.sync_did_finish.append(remove_references)\n"
        )
    elif problem == "class_body":
        source = original.replace(
            "class _Repeated(_MediaParser):",
            "class _Repeated(_MediaParser):\n    raise AssertionError()",
        )
    elif problem == "shadow":
        source = original.replace(
            "class _MediaParser",
            "def abstractmethod(f): raise AssertionError()\nclass _MediaParser",
        )
    elif problem == "subclass":
        source = original.replace(
            "class _MediaParser(HTMLParser, ABC):",
            "class _MediaParser(HTMLParser, ABC):\n    def __init_subclass__(cls): raise AssertionError()",
        )
    elif problem == "parser":
        source = original.replace(
            "self, field: str, folder: Path", "self, extra, field: str, folder: Path"
        )
    elif problem == "callback":
        source = original.replace(
            "def handle_data(self, data:", "def handle_data(self, extra, data:"
        )
    elif problem == "abstract":
        source = original.replace("    def _sound", "    def changed", 1)
    elif problem == "factory":
        path = directory / "missing_media.py"
        original = path.read_text()
        source = original.replace("class ReferenceScan:", "class ReferenceScan:\n    extra: int")
    else:
        source = original.replace(
            "def remove_references(field:", "def remove_references(extra, field:"
        )
    path.write_text(source)
    result = sync()
    assert (result.failed if problem == "import" else result.restart) == [PACKAGE]
    assert {k: v for k, v in sys.modules.items() if k.partition(".")[0] == PACKAGE} == before
    assert addon.Inventory is old and not hasattr(addon, "empty_markup")
    assert addon.references is before[PACKAGE + ".references"]
    path.write_text(original)
    assert sync().updated == [PACKAGE]


def test_parser_upgrade_does_not_import_unloaded_cleanup_code(media):
    addon, directory, sync = media
    original = sys.modules.pop(PACKAGE + ".duplicates")
    try:
        (directory / "duplicates.py").write_text("raise AssertionError('unexpected startup')\n")
        assert sync().restart == [PACKAGE]
        assert addon.duplicates is original
    finally:
        sys.modules[PACKAGE + ".duplicates"] = original
