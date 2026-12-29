"""Reject dataclass layout changes that would reinterpret existing calls."""

from __future__ import annotations

import ast
import gc
import sys
from dataclasses import fields, replace
from functools import partial
from types import FrameType, ModuleType

from .records import GENERATED_METHODS, Record
from .state import RestartRequired


def _name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _check_call(
    call: ast.Call, direct: bool, replacements: set[str], prefix: int, removed: set[str]
) -> None:
    name = _name(call.func)
    if name == "astuple":
        raise RestartRequired
    if removed and name in {"getattr", "setattr", "delattr", "hasattr"}:
        if len(call.args) < 2 or not isinstance(call.args[1], ast.Constant):
            raise RestartRequired
    indirect = name in {"cls", "__class__"} or (
        isinstance(call.func, ast.Call) and _name(call.func.func) == "type"
    )
    if direct or indirect:
        if len(call.args) > prefix or any(isinstance(arg, ast.Starred) for arg in call.args):
            raise RestartRequired
    if direct or indirect or name in replacements:
        if any(kw.arg is None or kw.arg in removed for kw in call.keywords):
            raise RestartRequired


def _aliases(module: ModuleType, nodes: list[ast.AST], owner: type) -> tuple[set[str], set[str]]:
    names = {name for name, value in vars(module).items() if value is owner}
    names.add(owner.__name__)
    replacements = {name for name, value in vars(module).items() if value is replace}
    replacements.update({"replace", "__replace__"})
    for node in nodes:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in names:
                    names.add(alias.asname or alias.name)
                if alias.name in replacements:
                    replacements.add(alias.asname or alias.name)
                if alias.name in {"*", "astuple"}:
                    raise RestartRequired
    return names, replacements


def _uses(
    nodes: list[ast.AST], names: set[str], replacements: set[str], prefix: int, removed: set[str]
) -> None:
    """Allow direct calls through the unchanged positional prefix and type hints."""
    allowed: set[ast.AST] = set()
    for node in nodes:
        if isinstance(node, ast.Call):
            _check_call(node, _name(node.func) in names, replacements, prefix, removed)
            allowed.add(node.func)
        elif isinstance(node, ast.ClassDef):
            allowed.update(node.bases)
        elif isinstance(node, (ast.AnnAssign, ast.arg)) and node.annotation:
            allowed.update(ast.walk(node.annotation))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            allowed.update(ast.walk(node.returns))
        elif isinstance(node, ast.Attribute) and node.attr in removed:
            raise RestartRequired
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in removed or node.value in names:
                raise RestartRequired

    # A class saved as a factory, passed to partial or used in a positional
    # pattern can consume arguments without a visible constructor call.
    for node in nodes:
        if isinstance(node, (ast.Name, ast.Attribute)) and _name(node) in names:
            if node not in allowed:
                raise RestartRequired


def _check_retained(
    owner: type, sources: dict[ModuleType, bytes], prefix: int, removed: set[str]
) -> None:
    if gc.get_freeze_count():
        raise RestartRequired
    generated = tuple(vars(owner)[name] for name in GENERATED_METHODS)
    # A callback may keep the old function itself, even without a bound method.
    # The class mapping proxy wraps the dictionary that owns these functions.
    (namespace,) = gc.get_referents(vars(owner))
    for ref in gc.get_referrers(*generated):
        if ref is not namespace and ref is not generated:
            raise RestartRequired
    # An external module can retain either the class or a module exposing it.
    exports = [m for m in sources if any(value is owner for value in vars(m).values())]
    for ref in gc.get_referrers(owner, *exports):
        if type(ref) is dict and type(ref.get("__name__")) is str:
            other = sys.modules.get(ref["__name__"])
            if type(other) is ModuleType and ref is vars(other) and other not in sources:
                raise RestartRequired
        if type(ref) is partial:
            if (
                ref.func is not owner
                or len(ref.args) > prefix
                or removed.intersection(ref.keywords)
            ):
                raise RestartRequired


def _check_active(sources: dict[ModuleType, bytes]) -> None:
    # Active callbacks continue executing their old bytecode after a patch.
    active = {id(vars(module)) for module in sources}
    for current in sys._current_frames().values():
        frame: FrameType | None = current
        while frame:
            if id(frame.f_globals) in active:
                raise RestartRequired
            frame = frame.f_back


def check_callers(records: list[Record], sources: dict[ModuleType, bytes]) -> None:
    trees: dict[ModuleType, list[ast.AST]] = {}
    for record in records:
        old = [item.name for item in fields(record.owner)]
        new = [item.name for item in fields(record.candidate)]
        if old == new[: len(old)]:
            continue
        prefix = 0
        for before, after in zip(old, new):
            if before != after:
                break
            prefix += 1
        if not trees:
            _check_active(sources)
            trees = {module: list(ast.walk(ast.parse(data))) for module, data in sources.items()}
        removed = set(old) - set(new)
        for module, nodes in trees.items():
            names, replacements = _aliases(module, nodes, record.owner)
            _uses(nodes, names, replacements, prefix, removed)
        _check_retained(record.owner, sources, prefix, removed)
