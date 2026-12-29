"""Replace the reloader's private modules while keeping Anki's hooks installed."""

from __future__ import annotations

import ast
import importlib
import logging
import sys
from importlib.abc import MetaPathFinder
from importlib.machinery import ModuleSpec, SourceFileLoader
from importlib.util import spec_from_file_location
from inspect import signature
from pathlib import Path
from types import CodeType, ModuleType
from typing import Any

from .patch import PackagePatch, RestartRequired


class _Loader(SourceFileLoader):
    def __init__(self, name: str, path: Path, source: bytes) -> None:
        super().__init__(name, str(path))
        self.source = source

    def get_code(self, fullname: str) -> CodeType:
        # Timestamp-based bytecode can miss same-size edits within one second.
        tree = ast.parse(self.source, self.path)
        # Standalone setup calls, including hook registration, belong in __init__.
        for node in tree.body:
            if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
                raise RestartRequired
        return compile(tree, self.path, "exec", dont_inherit=True)

    def exec_module(self, module: ModuleType) -> None:
        super().exec_module(module)
        # Keeping this loader in a module spec would retain each previous version.
        loader = SourceFileLoader(self.name, self.path)
        module.__loader__ = loader
        if module.__spec__ is not None:
            module.__spec__.loader = loader


class _Sources(MetaPathFinder):
    def __init__(self, package: ModuleType, files: dict[Path, bytes]) -> None:
        self.prefix = package.__name__ + "."
        self.root = Path(str(package.__file__)).resolve().parent
        self.files = files

    def find_spec(
        self, fullname: str, path: Any, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        if not fullname.startswith(self.prefix):
            return None
        child = fullname[len(self.prefix) :]
        filename = (self.root / f"{child}.py").resolve()
        if not child.isidentifier() or filename.parent != self.root:
            raise RestartRequired
        if filename not in self.files:
            self.files[filename] = filename.read_bytes()
        loader = _Loader(fullname, filename, self.files[filename])
        return spec_from_file_location(fullname, filename, loader=loader)


def _detach(package: ModuleType, prefix: str) -> dict[str, ModuleType]:
    children = {}
    for name in list(sys.modules):
        if name.startswith(prefix):
            module = children[name] = sys.modules.pop(name)
            member = name[len(prefix) :]
            if vars(package).get(member) is module:
                vars(package).pop(member, None)
    return children


def upgrade(manager: Any, session: Any, files: dict[Path, bytes]) -> Any:
    package = sys.modules[__package__]
    entry = Path(str(package.__file__)).resolve()
    if entry not in files or entry not in session.sources:
        raise RestartRequired

    # Never re-execute the entry point. Compatible edits retain callback identity.
    hooks = PackagePatch(package)
    hooks.prepare(package, session.sources[entry], files[entry])
    if hooks.overrides or any(hook.removing for hook in hooks.hooks):
        raise RestartRequired

    finder = _Sources(package, files)
    previous = _detach(package, finder.prefix)
    sys.meta_path.insert(0, finder)
    try:
        engine = importlib.import_module(finder.prefix + "reload")
        replacement = engine.ReloadSession(manager)
        replacement.sources.update(session.sources)
        replacement.sources.update(files)
        replacement._warned.update(getattr(session, "_warned", {}))
        replacement.installed.update(getattr(session, "installed", {}))
        try:
            signature(replacement.reload_changed).bind(manager)
            signature(replacement._process).bind("", {}, manager, engine.Result())
        except (AttributeError, TypeError, ValueError):
            raise RestartRequired from None
        exports = dict(
            ReloadSession=engine.ReloadSession, Result=engine.Result, _session=replacement
        )
        # Even unchanged imports can reference modules detached by this upgrade.
        for name, ref in hooks.layouts[package].imports.items():
            if name not in exports and ref.source.partition(".")[0] == package.__name__:
                hooks.imports[package, name] = ref
        hooks.apply({package: files[entry]})
        replacement.sources.update(hooks.added_sources)
        vars(package).update(exports)
        return replacement
    except BaseException:
        _detach(package, finder.prefix)
        sys.modules.update(previous)
        for name, module in previous.items():
            setattr(package, name[len(finder.prefix) :], module)
        raise
    finally:
        sys.meta_path.remove(finder)


def enable_on_next_sync() -> str:
    """One-time Debug Console entry for a running version that skips itself."""
    package = sys.modules[__package__]
    session = vars(package).get("_session")
    if session is None:
        return "No active reload session."
    if hasattr(session, "_warned") or getattr(session, "_upgrade_pending", False):
        return "Self-update already enabled."
    original = session.reload_changed
    root = Path(str(package.__file__)).resolve().parent

    def first_sync(manager: Any) -> Any:
        try:
            files = {p: p.read_bytes() for p in session.sources if p.parent == root}
            active = upgrade(manager, session, files)
        except Exception:
            logging.getLogger(__name__).exception("Unable to upgrade reload session")
            return original(manager)
        del session.reload_changed
        del session._upgrade_pending
        result = active.reload_changed(manager)
        result.updated.insert(0, package.__name__)
        return result

    session.reload_changed = first_sync
    session._upgrade_pending = True
    return "Self-update queued for the next manual Sync."
