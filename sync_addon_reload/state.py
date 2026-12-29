"""Stage state for instances that predate a change to their class."""

from __future__ import annotations

import ast
import gc
from dataclasses import MISSING, Field, dataclass
from functools import partial
from types import GetSetDescriptorType
from typing import Any, Callable

Factory = Callable[[], Any]


class RestartRequired(Exception):
    """The edit cannot be applied to the running objects."""


def literal(node: ast.expr) -> Any:
    try:
        return ast.literal_eval(node)
    except (TypeError, ValueError):
        raise RestartRequired from None


def _literal_factory(expr: ast.expr) -> Factory:
    # literal_eval accepts set(), even when the add-on shadows that name.
    if any(isinstance(node, ast.Call) for node in ast.walk(expr)):
        raise RestartRequired
    literal(expr)
    return partial(literal, expr)


def plain_class(cls: type, base: type = object) -> None:
    if type(cls) is not type or cls.__base__ is not base or len(cls.__bases__) != 1:
        raise RestartRequired
    namespace = vars(cls)
    if base is object and not isinstance(namespace.get("__dict__"), GetSetDescriptorType):
        raise RestartRequired
    if base is not object and "__dict__" in namespace:
        raise RestartRequired
    if namespace.keys() & {
        "__slots__",
        "__new__",
        "__del__",
        "__getattribute__",
        "__getattr__",
        "__setattr__",
        "__delattr__",
    }:
        raise RestartRequired


def _field(node: ast.stmt) -> tuple[str, ast.expr]:
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        target = node.target
    else:
        raise RestartRequired
    if (
        not isinstance(target, ast.Attribute)
        or not isinstance(target.value, ast.Name)
        or target.value.id != "self"
        or target.attr.startswith("__")
        or node.value is None
    ):
        raise RestartRequired
    return target.attr, node.value


def _statements(init: ast.FunctionDef) -> list[ast.stmt]:
    args = [*init.args.posonlyargs, *init.args.args]
    if not args or args[0].arg != "self":
        raise RestartRequired
    for node in ast.walk(init):
        if isinstance(node, (ast.Return, ast.Yield, ast.YieldFrom)):
            raise RestartRequired
        if isinstance(node, ast.Name) and node.id == "self" and not isinstance(node.ctx, ast.Load):
            raise RestartRequired
    return [node for node in init.body if not isinstance(node, ast.Pass)]


def _same_field(old: ast.stmt, new: ast.stmt) -> bool:
    """A scalar default edit affects future instances, leaving live values alone."""
    if ast.dump(old) == ast.dump(new):
        return True
    if not isinstance(old, (ast.Assign, ast.AnnAssign)) or not isinstance(
        new, (ast.Assign, ast.AnnAssign)
    ):
        return False
    if type(old) is not type(new):
        return False
    if not isinstance(old.value, ast.Constant) or not isinstance(new.value, ast.Constant):
        return False
    if type(old.value.value) is not type(new.value.value):
        return False
    return _field(old)[0] == _field(new)[0]


def helper_factory(cls: type, init: ast.FunctionDef) -> Factory:
    """Build a plain helper from its declared data without calling add-on code."""
    plain_class(cls)
    args = init.args
    if len(args.posonlyargs + args.args) != 1 or args.kwonlyargs or args.vararg or args.kwarg:
        raise RestartRequired
    fields = {}
    for stmt in _statements(init):
        name, expr = _field(stmt)
        if name in vars(cls) or name in fields:
            raise RestartRequired
        fields[name] = _literal_factory(expr)

    def build() -> Any:
        obj: Any = object.__new__(cls)
        vars(obj).update({name: factory() for name, factory in fields.items()})
        return obj

    return build


@dataclass
class Migration:
    cls: type
    fields: dict[str, ast.expr]

    @classmethod
    def plan(cls, owner: type, old: ast.FunctionDef, new: ast.FunctionDef) -> Migration:
        plain_class(owner)
        if type.__subclasses__(owner):
            raise RestartRequired
        previous = iter(_statements(old))
        current = next(previous, None)
        used = {node.attr for node in ast.walk(old) if isinstance(node, ast.Attribute)}
        fields = {}
        for stmt in _statements(new):
            if current and _same_field(current, stmt):
                current = next(previous, None)
                continue
            name, value = _field(stmt)
            if name in used or name in fields or name in vars(owner):
                raise RestartRequired
            fields[name] = value
        if current is not None:
            raise RestartRequired
        return cls(owner, fields)

    def factories(self, resolve: Callable[[type, str], Factory]) -> dict[str, Factory]:
        result: dict[str, Factory] = {}
        for name, expr in self.fields.items():
            if isinstance(expr, ast.Call):
                if not isinstance(expr.func, ast.Name) or expr.args or expr.keywords:
                    raise RestartRequired
                result[name] = resolve(self.cls, expr.func.id)
            else:
                result[name] = _literal_factory(expr)
        return result


def _disposable(value: Any, field: Field[Any]) -> bool:
    # Avoid invoking user equality or truthiness while checking discarded data.
    if field.default is not MISSING:
        return value is field.default
    return (
        type(value) is field.default_factory
        and any(type(value) is t for t in (list, dict, set, tuple))
        and not value
    )


def prepare_instances(
    by_type: dict[int, dict[str, Factory]],
    removals: dict[int, dict[str, Field[Any]]],
) -> list[tuple[dict[str, Any], dict[str, Any], tuple[str, ...]]]:
    """Include instances retained only by bound callbacks, timers or other add-ons."""
    if not by_type and not removals:
        return []
    if gc.get_freeze_count():
        raise RestartRequired
    pending = []
    seen: set[int] = set()
    for obj in gc.get_objects():
        key = id(type(obj))
        if key not in by_type and key not in removals:
            continue
        fields = by_type.get(key, {})
        removed = removals.get(key, {})
        state = object.__getattribute__(obj, "__dict__")
        if type(state) is not dict or id(state) in seen or state.keys() & fields.keys():
            raise RestartRequired
        seen.add(id(state))
        for name, field in removed.items():
            if name not in state or not _disposable(state[name], field):
                raise RestartRequired
        pending.append(
            (state, {name: factory() for name, factory in fields.items()}, tuple(removed))
        )
    return pending
