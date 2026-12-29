"""Reconcile direct Anki hook registrations without replaying add-on startup."""

from __future__ import annotations

import ast
import inspect
import sys
from dataclasses import dataclass
from types import CodeType, FrameType, FunctionType, MethodType, ModuleType
from typing import Any, Iterator

from .state import RestartRequired, plain_class


def _reference(node: ast.expr, scope: dict[str, Any]) -> Any:
    """Resolve names and aliases without running add-on code or descriptors."""
    if isinstance(node, ast.Name):
        return scope.get(node.id)
    if isinstance(node, ast.Attribute):
        return inspect.getattr_static(_reference(node.value, scope), node.attr, None)
    return None


@dataclass
class Hook:
    module: ModuleType
    target: ast.Attribute
    callback: ast.expr
    later: list[ast.stmt]
    removing: bool = False

    @classmethod
    def parse(
        cls, module: ModuleType, node: ast.stmt, later: list[ast.stmt], removing: bool
    ) -> Hook:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            raise RestartRequired
        call = node.value
        if (
            not isinstance(call.func, ast.Attribute)
            or call.func.attr != "append"
            or not isinstance(call.func.value, ast.Attribute)
            or len(call.args) != 1
            or call.keywords
        ):
            raise RestartRequired
        return cls(module, call.func.value, call.args[0], later, removing)

    def _precedes_registered_callback(self, hook: Any) -> bool:
        # Earlier registrations used the live bindings. Different names can
        # resolve to the same hook or share its underlying callback list.
        for statement in self.later:
            for node in ast.walk(statement):
                if isinstance(node, ast.Attribute) and node.attr == "append":
                    target = _reference(node.value, vars(self.module))
                    if (
                        target is hook
                        or inspect.getattr_static(target, "_hooks", None) is hook._hooks
                    ):
                        return True
        return False

    def resolve(self, scope: dict[str, Any]) -> tuple[Any, Any]:
        source = _reference(self.target.value, scope)
        gui = getattr(sys.modules.get("aqt"), "gui_hooks", None)
        if source is None or (source is not gui and source is not sys.modules.get("anki.hooks")):
            raise RestartRequired
        hook = vars(source).get(self.target.attr)
        if (
            self.target.attr == "main_window_did_init"
            or type(getattr(hook, "_hooks", None)) is not list
            or executing(hook.__call__)
            or self._precedes_registered_callback(hook)
        ):
            raise RestartRequired
        return hook, self._callback(scope)

    def _callback(self, scope: dict[str, Any]) -> Any:
        node = self.callback
        if isinstance(node, ast.Name):
            return scope.get(node.id)
        if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
            raise RestartRequired
        instance = scope.get(node.value.id)
        owner = type(instance)
        plain_class(owner)
        if owner.__module__ != self.module.__name__ or node.attr in vars(instance):
            raise RestartRequired
        method = scope.get(owner.__name__ + "." + node.attr, vars(owner).get(node.attr))
        if not isinstance(method, FunctionType):
            raise RestartRequired
        return MethodType(method, instance)


def executing(function: Any) -> bool:
    """Also detect generated Anki hook loops running in another thread."""
    code = getattr(function, "__code__", None)
    for current in sys._current_frames().values():
        frame: FrameType | None = current
        while frame is not None:
            if frame.f_code is code:
                return True
            frame = frame.f_back
    return False


def startup_changes(
    before: ast.Module, after: ast.Module
) -> Iterator[tuple[ast.stmt, list[ast.stmt], bool]]:
    """Keep the relative order of all surviving startup statements."""
    current = {ast.dump(node) for node in after.body}
    remaining = []
    for node in before.body:
        if ast.dump(node) in current:
            remaining.append(node)
        else:
            yield node, [], True
    previous = [ast.dump(node) for node in remaining]
    kept: list[ast.stmt] = []
    for node in after.body:
        statement = ast.dump(node)
        if len(kept) < len(previous) and statement == previous[len(kept)]:
            kept.append(node)
            continue
        if statement in previous:
            raise RestartRequired
        yield node, remaining[len(kept) :], False
    if len(kept) != len(previous):
        raise RestartRequired
    after.body = kept


def _identity(callback: Any) -> tuple[int, int]:
    if isinstance(callback, MethodType):
        return id(callback.__func__), id(callback.__self__)
    return id(callback), 0


def register(
    hooks: list[Hook],
    bindings: dict[tuple[ModuleType, str], Any],
    codes: dict[FunctionType, CodeType],
    defaults: dict[FunctionType, tuple[tuple[Any, ...], dict[str, Any]]],
) -> None:
    pending = []
    seen = set()
    for spec in hooks:
        scope = vars(spec.module).copy()
        if not spec.removing:
            scope.update({k: v for (m, k), v in bindings.items() if m is spec.module})
        hook, callback = spec.resolve(scope)
        function = callback.__func__ if isinstance(callback, MethodType) else callback
        if not isinstance(function, FunctionType) or function.__globals__ is not vars(spec.module):
            raise RestartRequired
        identity = _identity(callback)
        key = (id(hook._hooks), identity)
        matches = [item for item in hook._hooks if _identity(item) == identity]
        if key in seen or len(matches) != (1 if spec.removing else 0):
            raise RestartRequired
        if spec.removing:
            if isinstance(spec.callback, ast.Name) and function.__qualname__ != spec.callback.id:
                raise RestartRequired
            callback = matches[0]
        else:
            _check_call(hook, callback, function, codes.get(function), defaults.get(function))
        seen.add(key)
        pending.append((hook, callback, spec.removing))
    _apply_hooks(pending)


def _apply_hooks(pending: list[tuple[Any, Any, bool]]) -> None:
    snapshots = [(hook._hooks, hook._hooks.copy()) for hook, _, _ in pending]
    try:
        for hook, callback, removing in pending:
            if removing:
                # List.remove compares unrelated callbacks using arbitrary __eq__.
                items = hook._hooks
                (index,) = [i for i, item in enumerate(items) if item is callback]
                del items[index]
            else:
                hook.append(callback)
    except BaseException:
        for callbacks, original in snapshots:
            callbacks[:] = original
        raise


def staged_signature(
    function: FunctionType,
    code: CodeType | None,
    defaults: tuple[tuple[Any, ...], dict[str, Any]] | None,
) -> inspect.Signature:
    if defaults is None:
        defaults = (function.__defaults__ or (), function.__kwdefaults__ or {})
    candidate = FunctionType(
        code or function.__code__, function.__globals__, None, defaults[0], function.__closure__
    )
    candidate.__kwdefaults__ = defaults[1]
    if (
        inspect.isgeneratorfunction(candidate)
        or inspect.iscoroutinefunction(candidate)
        or inspect.isasyncgenfunction(candidate)
    ):
        raise RestartRequired
    return inspect.signature(candidate)


def _check_call(
    hook: Any,
    callback: Any,
    function: FunctionType,
    code: CodeType | None,
    defaults: tuple[tuple[Any, ...], dict[str, Any]] | None,
) -> None:
    # Anki's generated hooks pass each declared argument positionally.
    args = inspect.signature(hook.__call__).parameters.values()
    if any(p.kind not in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in args):
        raise RestartRequired
    try:
        staged_signature(function, code, defaults).bind(
            *([None] * (len(args) + isinstance(callback, MethodType)))
        )
    except TypeError:
        raise RestartRequired from None
