"""Stage reversible edits to ordinary Python methods on loaded Anki classes."""

from __future__ import annotations

import ast
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from inspect import Parameter
from types import FunctionType, ModuleType
from typing import TYPE_CHECKING, Any, Iterable, Iterator

from .registrations import executing, staged_signature
from .state import RestartRequired

if TYPE_CHECKING:
    from .patch import PackagePatch


@dataclass
class Installed:
    owner: type
    name: str
    original: FunctionType
    replacement: FunctionType
    alias: str | None


Key = tuple[ModuleType, str]


def _assignment(node: ast.stmt) -> ast.Assign:
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        raise RestartRequired
    return node


def _matches(node: ast.expr, expression: str) -> bool:
    return ast.dump(node) == ast.dump(ast.parse(expression, mode="eval").body)


def _guard(node: ast.stmt, scope: dict[str, Any]) -> tuple[ast.Assign, str | None]:
    if not isinstance(node, ast.If):
        return _assignment(node), None
    version = scope.get("appVersion")
    if (
        type(version) is not str
        or version != vars(sys.modules["aqt"]).get("appVersion")
        or not _matches(node.test, f"appVersion == {version!r}")
        or node.orelse
    ):
        raise RestartRequired
    if len(node.body) == 1:
        return _assignment(node.body[0]), None

    # Guarded capture of the stock method, as in toggle_bottom_pane.
    if len(node.body) != 2 or not isinstance(node.body[1], ast.If):
        raise RestartRequired
    capture = _assignment(node.body[0])
    alias = capture.targets[0]
    check = node.body[1]
    if not isinstance(alias, ast.Name) or len(check.body) != 1 or check.orelse:
        raise RestartRequired
    assignment = _assignment(check.body[0])
    target = assignment.targets[0]
    if not isinstance(target, ast.Attribute) or not isinstance(target.value, ast.Name):
        raise RestartRequired
    owner = scope.get(target.value.id)
    if type(owner) is not type or "hasattr" in scope or "getattr" in scope:
        raise RestartRequired
    expected = (
        f"getattr({alias.id}, '__module__', None) == {owner.__module__!r} "
        f"and not hasattr({alias.id}, '__wrapped__')"
    )
    if not _matches(
        capture.value, f"getattr({target.value.id}, {target.attr!r}, None)"
    ) or not _matches(check.test, expected):
        raise RestartRequired
    return assignment, alias.id


def _stock(owner: type, name: str) -> FunctionType:
    if name.startswith("__"):
        raise RestartRequired
    source = sys.modules.get(owner.__module__)
    method = vars(owner).get(name)
    if (
        source is None
        or owner.__module__.partition(".")[0] not in {"aqt", "anki"}
        or vars(source).get(owner.__name__) is not owner
        or not isinstance(method, FunctionType)
        or method.__globals__ is not vars(source)
        or method.__module__ != owner.__module__
        or method.__qualname__ != f"{owner.__name__}.{name}"
        or method.__code__.co_name != name
        or hasattr(method, "__wrapped__")
    ):
        raise RestartRequired
    return method


def _callback(expr: ast.expr, original: str) -> tuple[str, str]:
    if isinstance(expr, ast.Name):
        return expr.id, "replace"
    if (
        not isinstance(expr, ast.Call)
        or not isinstance(expr.func, ast.Name)
        or expr.func.id != "wrap"
        or expr.keywords
        or len(expr.args) not in (2, 3)
        or ast.unparse(expr.args[0]) != original
        or not isinstance(expr.args[1], ast.Name)
    ):
        raise RestartRequired
    mode = "after"
    if len(expr.args) == 3:
        arg = expr.args[2]
        if (
            not isinstance(arg, ast.Constant)
            or not isinstance(arg.value, str)
            or arg.value not in ("around", "before", "after")
        ):
            raise RestartRequired
        mode = arg.value
    return expr.args[1].id, mode


def _compatible(
    original: FunctionType, callback: FunctionType, mode: str, patch: PackagePatch
) -> None:
    expected = list(staged_signature(original, None, None).parameters.values())
    signature = staged_signature(callback, patch.codes.get(callback), patch.defaults.get(callback))
    actual = list(signature.parameters.values())
    if mode == "around":
        if (
            not actual
            or actual[-1].name != "_old"
            or actual.pop().kind not in (Parameter.KEYWORD_ONLY, Parameter.POSITIONAL_OR_KEYWORD)
        ):
            raise RestartRequired
    if not expected or len(expected) != len(actual):
        raise RestartRequired
    for i, (old, new) in enumerate(zip(expected, actual)):
        if (
            old.kind in (Parameter.VAR_POSITIONAL, Parameter.VAR_KEYWORD)
            or old.kind != new.kind
            or ((i or mode == "replace") and old.name != new.name)
            or (old.default is not Parameter.empty and new.default is Parameter.empty)
        ):
            raise RestartRequired


def _wrap(scope: dict[str, Any], old: FunctionType, new: FunctionType, mode: str) -> FunctionType:
    if mode == "replace":
        return new
    hooks = sys.modules.get("anki.hooks")
    wrap = scope.get("wrap")
    if (
        hooks is None
        or not isinstance(wrap, FunctionType)
        or wrap is not vars(hooks).get("wrap")
        or wrap.__globals__ is not vars(hooks)
        or wrap.__qualname__ != "wrap"
    ):
        raise RestartRequired
    method = wrap(old, new, mode)
    if not isinstance(method, FunctionType) or getattr(method, "__wrapped__", None) is not old:
        raise RestartRequired
    return method


def _install(patch: PackagePatch, module: ModuleType, node: ast.stmt) -> Installed:
    scope = {**vars(module), **{k: v for (m, k), v in patch.bindings.items() if m is module}}
    assignment, alias = _guard(node, scope)
    target = assignment.targets[0]
    if not isinstance(target, ast.Attribute) or not isinstance(target.value, ast.Name):
        raise RestartRequired
    owner = scope.get(target.value.id)
    if type(owner) is not type:
        raise RestartRequired
    old = _stock(owner, target.attr)
    name, mode = _callback(assignment.value, alias or ast.unparse(target))
    callback = scope.get(name)
    if (
        not isinstance(callback, FunctionType)
        or callback.__globals__ is not vars(module)
        or callback.__qualname__ != name
        or name not in patch.layouts[module].functions
    ):
        raise RestartRequired
    _compatible(old, callback, mode, patch)
    if alias:
        if alias in scope or alias.startswith("__") or mode == "replace":
            raise RestartRequired
        patch.bindings[module, alias] = old
    return Installed(owner, target.attr, old, _wrap(scope, old, callback, mode), alias)


def _release_alias(module: ModuleType, item: Installed, sources: Iterable[bytes]) -> None:
    name = item.alias
    if not name or vars(module).get(name) is not item.original:
        raise RestartRequired
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if (
                (isinstance(node, ast.Name) and node.id == name)
                or (isinstance(node, ast.Attribute) and node.attr == name)
                or (isinstance(node, ast.Constant) and node.value == name)
                or (isinstance(node, ast.alias) and node.name in {name, "*"})
            ):
                raise RestartRequired


@contextmanager
def override_methods(
    patch: PackagePatch, sources: dict[ModuleType, bytes], removed: object
) -> Iterator[None]:
    if not patch.overrides:
        yield
        return
    pending = patch.installed.copy()
    changes = []
    targets = set()
    for module, node, removing in patch.overrides:
        key = (module, ast.dump(node))
        if removing:
            saved = pending.pop(key, None)
            if saved is None:
                raise RestartRequired
            item = saved
            if item.alias:
                _release_alias(module, item, [*sources.values(), *patch.added_sources.values()])
                patch.bindings[module, item.alias] = removed
            before, after = item.replacement, item.original
        else:
            if key in pending:
                raise RestartRequired
            item = pending[key] = _install(patch, module, node)
            before, after = item.original, item.replacement
        target = (item.owner, item.name)
        if target in targets or executing(before):
            raise RestartRequired
        targets.add(target)
        changes.append((item, before, after))

    applied = []
    try:
        for item, before, after in changes:
            if vars(item.owner).get(item.name) is not before:
                raise RestartRequired
            setattr(item.owner, item.name, after)
            applied.append((item, before, after))
        yield
    except BaseException:
        for item, before, after in reversed(applied):
            if vars(item.owner).get(item.name) is after:
                setattr(item.owner, item.name, before)
        raise
    patch.installed.clear()
    patch.installed.update(pending)
