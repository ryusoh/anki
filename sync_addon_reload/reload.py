"""Refresh live Python callbacks without executing add-on startup code twice."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from .media import CleanupBusy, parser_changed, refresh_media
from .overrides import Installed, Key
from .patch import PackagePatch, RestartRequired
from .self_update import upgrade

logger = logging.getLogger(__name__)

# These add-ons reuse the script text across WebViews.
_CACHED_SCRIPTS = {
    "stats_page_customizer": ("injected.js", "JS_CODE"),
    "animated_glass_background": ("web/glass_effect.js", "_glass_effect_js"),
    "background_cpu_governor": ("web/governor.js", "_governor_js_cache"),
}


@dataclass
class Result:
    updated: list[str] = field(default_factory=list)
    restart: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    busy: list[str] = field(default_factory=list)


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
        self.installed: dict[Key, Installed] = {}
        self._warned: dict[str, dict[Path, bytes]] = {}
        for modules in _loaded(manager).values():
            for path in modules:
                try:
                    self.sources[path] = path.read_bytes()
                except OSError:
                    logger.exception("Unable to snapshot %s", path)

    def reload_changed(self, manager: Any) -> Result:
        result = Result()
        packages = _loaded(manager)
        own = packages.pop(__package__, None)
        active = self._process(__package__, own, manager, result) if own else self
        for name, modules in packages.items():
            active._process(name, modules, manager, result)
        return result

    def _process(
        self, name: str, modules: dict[Path, ModuleType], manager: Any, result: Result
    ) -> ReloadSession:
        sources: dict[Path, bytes] = {}
        active = self
        try:
            sources = {path: path.read_bytes() for path in modules}
            if name == __package__:
                if any(
                    path in self.sources and self.sources[path] != data
                    for path, data in sources.items()
                ):
                    active = upgrade(manager, self, sources)
                    result.updated.append(name)
            elif self._refresh(name, modules, sources):
                result.updated.append(name)
            active._warned.pop(name, None)
        except CleanupBusy:
            # Self-update can hand us the previous engine's Result object.
            result.busy = [name]
        except RestartRequired:
            # A pending update must still be retried on the next manual Sync.
            pending = {p: data for p, data in sources.items() if self.sources.get(p) != data}
            if self._warned.get(name) != pending:
                self._warned[name] = pending
                result.restart.append(name)
        except Exception:
            logger.exception("Unable to reload %s", name)
            result.failed.append(name)
        return active

    def _refresh(
        self, name: str, modules: dict[Path, ModuleType], sources: dict[Path, bytes]
    ) -> bool:
        if name == "broken_media_cleanup" and parser_changed(self.sources, sources):
            refresh_media(sys.modules[name], modules, self.sources, sources)
            self.sources.update(sources)
            return True
        patch = PackagePatch(sys.modules[name], self.installed)
        script = None
        for path, source in sources.items():
            module = modules[path]
            old = self.sources.get(path)
            if old is not None and old != source:
                if path.suffix == ".js":
                    _, cache = _CACHED_SCRIPTS[name]
                    if cache not in vars(module):
                        raise RestartRequired
                    if not source.strip():
                        raise ValueError("Empty script")
                    script = (module, cache, source.decode("utf-8"))
                else:
                    patch.prepare(module, old, source)

        changed = patch.apply(
            {modules[p]: data for p, data in sources.items() if p.suffix == ".py"}
        )
        if script:
            module, cache, text = script
            vars(module)[cache] = text
        self.sources.update(sources)
        self.sources.update(patch.added_sources)
        return changed or script is not None
