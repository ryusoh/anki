"""Refresh live Python callbacks without executing add-on startup code twice."""

from __future__ import annotations

import ast
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FunctionType, ModuleType
from typing import Any

logger = logging.getLogger(__name__)

# These add-ons reuse the script text across WebViews.
_CACHED_SCRIPTS = {
    "stats_page_customizer": ("injected.js", "JS_CODE"),
    "animated_glass_background": ("web/glass_effect.js", "_glass_effect_js"),
    "background_cpu_governor": ("web/governor.js", "_governor_js_cache"),
}


class RestartRequired(Exception):
    """The edit cannot be applied to the running objects."""


@dataclass
class Result:
    updated: list[str] = field(default_factory=list)
    restart: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def _layout(source: bytes) -> tuple[ast.Module, dict[str, str]]:
    """Separate ordinary function bodies from the code executed at import."""
    tree = ast.parse(source)
    bodies: dict[str, str] = {}

    def collect(node: ast.stmt, prefix: str = "") -> None:
        if isinstance(node, ast.FunctionDef) and not node.decorator_list:
            name = prefix + node.name
            if name in bodies:
                raise RestartRequired
            bodies[name] = ast.dump(node)
            node.body = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef) and not node.decorator_list:
            for method in node.body:
                collect(method, node.name + ".")
        else:
            collect(node)
    return tree, bodies


def _definition(code: CodeType, name: str) -> CodeType:
    matches = [c for c in code.co_consts if isinstance(c, CodeType) and c.co_name == name]
    if len(matches) != 1:
        raise RestartRequired
    return matches[0]


def _changes(module: ModuleType, old: bytes, new: bytes) -> dict[FunctionType, CodeType]:
    code = compile(new, str(module.__file__), "exec", dont_inherit=True)
    layout, before = _layout(old)
    updated, after = _layout(new)
    if ast.dump(layout) != ast.dump(updated):
        raise RestartRequired

    # Direct calls in the remaining tree may already have installed UI or cached results.
    startup_calls = {
        node.func.id
        for node in ast.walk(updated)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    changes = {}
    for name, body in after.items():
        if before[name] == body:
            continue
        if name in startup_calls:
            raise RestartRequired
        owner, _, member = name.rpartition(".")
        namespace = vars(module)[owner] if owner else module
        function = vars(namespace).get(member)
        replacement = _definition(_definition(code, owner) if owner else code, member)
        if (
            not isinstance(function, FunctionType)
            or function.__globals__ is not vars(module)
            or function.__qualname__ != name
            or function.__code__.co_name != member
            or function.__code__.co_flags != replacement.co_flags
            or function.__code__.co_freevars != replacement.co_freevars
        ):
            raise RestartRequired
        changes[function] = replacement
    return changes


def _loaded(manager: Any) -> dict[str, dict[Path, ModuleType]]:
    root = Path(manager.addonsFolder()).resolve()
    packages: dict[str, dict[Path, ModuleType]] = {
        meta.dir_name: {}
        for meta in manager.all_addon_meta()
        if meta.enabled and meta.compatible() and meta.dir_name in sys.modules
    }
    for name, module in sys.modules.copy().items():
        package = name.partition(".")[0]
        if package not in packages or not isinstance(module, ModuleType):
            continue
        filename = vars(module).get("__file__")
        if not isinstance(filename, str) or not filename.endswith(".py"):
            continue
        path = Path(filename).resolve()
        if path.is_relative_to(root / package):
            packages[package][path] = module
            if name == package and name in _CACHED_SCRIPTS:
                script, _ = _CACHED_SCRIPTS[name]
                packages[package][path.parent / script] = module
    return packages


class ReloadSession:
    def __init__(self, manager: Any) -> None:
        self.sources: dict[Path, bytes] = {}
        for modules in _loaded(manager).values():
            for path in modules:
                try:
                    self.sources[path] = path.read_bytes()
                except OSError:
                    logger.exception("Unable to snapshot %s", path)

    def reload_changed(self, manager: Any) -> Result:
        result = Result()
        for name, modules in _loaded(manager).items():
            try:
                if self._refresh(name, modules):
                    result.updated.append(name)
            except RestartRequired:
                result.restart.append(name)
            except Exception:
                logger.exception("Unable to reload %s", name)
                result.failed.append(name)
        return result

    def _refresh(self, name: str, modules: dict[Path, ModuleType]) -> bool:
        changes = {}
        sources = {}
        script = None
        for path, module in modules.items():
            source = path.read_bytes()
            old = self.sources.get(path)
            if old is not None and old != source:
                if name == __package__:
                    raise RestartRequired
                if path.suffix == ".js":
                    _, cache = _CACHED_SCRIPTS[name]
                    if cache not in vars(module):
                        raise RestartRequired
                    if not source.strip():
                        raise ValueError("Empty script")
                    script = (module, cache, source.decode("utf-8"))
                else:
                    changes.update(_changes(module, old, source))
            sources[path] = source

        # Validate every changed module in the package before changing any live callback.
        for function, code in changes.items():
            function.__code__ = code
        if script:
            module, cache, text = script
            vars(module)[cache] = text
        self.sources.update(sources)
        return bool(changes or script)
