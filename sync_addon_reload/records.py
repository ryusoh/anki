"""Stage compatible data fields and generated methods on a temporary class."""

from __future__ import annotations

import ast
import builtins
import dataclasses
from dataclasses import MISSING, dataclass, fields
from types import FunctionType, GenericAlias, ModuleType
from typing import TYPE_CHECKING, Any

from .state import Factory, RestartRequired, literal, plain_class

if TYPE_CHECKING:
    from .patch import Layout

_GENERATED = (
    "__doc__",
    "__annotations__",
    "__dataclass_fields__",
    "__init__",
    "__repr__",
    "__eq__",
    "__match_args__",
)


def _reference(expr: ast.expr, scope: dict[str, Any]) -> Any:
    if isinstance(expr, ast.Name):
        value = scope.get(expr.id, vars(builtins).get(expr.id, MISSING))
        if value is not MISSING:
            return value
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        if scope.get(expr.value.id) is dataclasses:
            return vars(dataclasses).get(expr.attr, MISSING)
    raise RestartRequired


def _annotation(expr: ast.expr, scope: dict[str, Any]) -> Any:
    if isinstance(expr, ast.Constant) and (expr.value is None or isinstance(expr.value, str)):
        return expr.value
    if isinstance(expr, ast.Subscript):
        origin = _reference(expr.value, scope)
        if not any(origin is cls for cls in (list, dict, set, tuple, frozenset)):
            raise RestartRequired
        args = expr.slice.elts if isinstance(expr.slice, ast.Tuple) else [expr.slice]
        return GenericAlias(origin, tuple(_annotation(arg, scope) for arg in args))
    value = _reference(expr, scope)
    if type(value) is not type and value is not Any:
        raise RestartRequired
    return value


def _default(expr: ast.expr, scope: dict[str, Any]) -> Any:
    if isinstance(expr, ast.Call):
        if (
            _reference(expr.func, scope) is not dataclasses.field
            or expr.args
            or len(expr.keywords) != 1
        ):
            raise RestartRequired
        option = expr.keywords[0]
        if option.arg == "default_factory":
            factory = _reference(option.value, scope)
            if not any(factory is cls for cls in (list, dict, set, tuple)):
                raise RestartRequired
            return dataclasses.field(default_factory=factory)
        if option.arg != "default":
            raise RestartRequired
        expr = option.value
    if any(isinstance(n, ast.Call) for n in ast.walk(expr)):
        raise RestartRequired
    value = literal(expr)
    try:
        hash(value)
    except TypeError:
        raise RestartRequired from None
    return value


def _declarations(node: ast.ClassDef) -> dict[str, ast.AnnAssign]:
    result = {}
    for stmt in node.body:
        if isinstance(stmt, ast.Pass) or (
            isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
        ):
            continue
        if (
            not isinstance(stmt, ast.AnnAssign)
            or not isinstance(stmt.target, ast.Name)
            or not stmt.simple
        ):
            raise RestartRequired
        name = stmt.target.id
        if name.startswith("__") or name in result:
            raise RestartRequired
        result[name] = stmt
    return result


def _annotation_tree(annotation: ast.expr) -> ast.expr:
    """Inspect a quoted annotation without evaluating it or changing its stored type."""
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        try:
            return ast.parse(annotation.value.strip(), mode="eval").body
        except (SyntaxError, ValueError):
            raise RestartRequired from None
    return annotation


def _check_members(node: ast.ClassDef, layout: Layout) -> None:
    # String annotations are classified against the live module by dataclasses.
    # A newly imported alias may not be bound there until the patch is published.
    markers = {"ClassVar", "InitVar", "KW_ONLY"}
    assigned = set()
    for name, stmt in _declarations(node).items():
        if f"{node.name}.{name}" in layout.functions:
            raise RestartRequired
        if stmt.value is not None:
            # A class-local binding can hide a factory from the enclosing module.
            if any(isinstance(n, ast.Name) and n.id in assigned for n in ast.walk(stmt.value)):
                raise RestartRequired
            assigned.add(name)
        for expr in ast.walk(_annotation_tree(stmt.annotation)):
            if isinstance(expr, ast.Name):
                ref = layout.imports.get(expr.id)
                if expr.id in markers or (ref and ref.member in markers):
                    raise RestartRequired
            if isinstance(expr, ast.Attribute) and expr.attr in markers:
                raise RestartRequired


def _check_class(module: ModuleType, owner: type, node: ast.ClassDef) -> None:
    plain_class(owner)
    if (
        owner.__module__ != module.__name__
        or owner.__qualname__ != node.name
        or type.__subclasses__(owner)
        or "__dataclass_fields__" not in vars(owner)
        or "__post_init__" in vars(owner)
        or vars(owner).get("__hash__") is not None
    ):
        raise RestartRequired
    for item in fields(owner):
        if vars(owner).get(item.name, MISSING) is not item.default:
            raise RestartRequired
    for name in ("__init__", "__eq__", "__repr__"):
        func = vars(owner).get(name)
        if name == "__repr__":
            func = getattr(func, "__wrapped__", None)
        if not isinstance(func, FunctionType) or func.__code__.co_filename != "<string>":
            raise RestartRequired


def _frozen(node: ast.ClassDef, scope: dict[str, Any]) -> bool:
    if (
        node.bases
        or node.keywords
        or len(node.decorator_list) != 1
        or getattr(node, "type_params", None)
    ):
        raise RestartRequired
    decorator = node.decorator_list[0]
    frozen = False
    if isinstance(decorator, ast.Call):
        if decorator.args:
            raise RestartRequired
        for arg in decorator.keywords:
            if (
                arg.arg != "frozen"
                or not isinstance(arg.value, ast.Constant)
                or type(arg.value.value) is not bool
            ):
                raise RestartRequired
            frozen = arg.value.value
        decorator = decorator.func
    if _reference(decorator, scope) is not dataclass:
        raise RestartRequired
    return frozen


def has_record_methods(module: ModuleType, node: ast.ClassDef) -> bool:
    owner = vars(module).get(node.name)
    if type(owner) is not type or "__dataclass_fields__" not in vars(owner):
        return False
    try:
        return not _frozen(node, vars(module))
    except RestartRequired:
        return False


def _build(
    module: ModuleType,
    node: ast.ClassDef,
    scope: dict[str, Any],
    postponed: bool,
    hints: dict[str, Any],
) -> type:
    frozen = _frozen(node, scope)
    declarations = _declarations(node)
    namespace: dict[str, Any] = {
        "__module__": module.__name__,
        "__annotations__": hints,
        "__doc__": ast.get_docstring(node, clean=False),
    }
    for name, stmt in declarations.items():
        if name not in hints:
            hints[name] = (
                ast.unparse(stmt.annotation) if postponed else _annotation(stmt.annotation, scope)
            )
        if stmt.value is not None:
            namespace[name] = _default(stmt.value, scope)

    # Only the standard decorator sees the temporary class. No add-on body runs.
    try:
        candidate: type = dataclass(type(node.name, (), namespace), frozen=frozen)
    except (TypeError, ValueError):
        raise RestartRequired from None
    if [f.name for f in fields(candidate)] != list(declarations):
        # ClassVar, InitVar and keyword-only sentinels are not ordinary fields.
        raise RestartRequired
    return candidate


def _constant(value: Any) -> Factory:
    return lambda: value


@dataclass
class Record:
    owner: type
    candidate: type
    additions: dict[str, Factory]

    def apply(self) -> None:
        namespace = vars(self.candidate)
        for name in (*_GENERATED, *namespace["__dataclass_fields__"]):
            if name in namespace:
                setattr(self.owner, name, namespace[name])
            elif name in vars(self.owner):
                delattr(self.owner, name)


def _prepare_record(
    module: ModuleType,
    before: ast.ClassDef,
    after: ast.ClassDef,
    scope: dict[str, Any],
    postponed: bool,
) -> Record:
    owner = vars(module).get(before.name)
    if type(owner) is not type:
        raise RestartRequired
    _check_class(module, owner, before)
    if _frozen(before, vars(module)) or _frozen(after, scope):
        raise RestartRequired
    old = _declarations(before)
    new = _declarations(after)
    if [f.name for f in fields(owner)] != list(old) or list(new)[: len(old)] != list(old):
        raise RestartRequired
    for name, stmt in old.items():
        if ast.dump(stmt.annotation) != ast.dump(new[name].annotation):
            raise RestartRequired
        if stmt.value is not None:
            _default(stmt.value, vars(module))
            if new[name].value is None:
                raise RestartRequired
    candidate = _build(module, after, scope, postponed, dict(owner.__annotations__))
    additions: dict[str, Factory] = {}
    for item in fields(candidate)[len(old) :]:
        if item.name in vars(owner) or new[item.name].value is None:
            raise RestartRequired
        if item.default_factory is not MISSING:
            additions[item.name] = item.default_factory
        else:
            additions[item.name] = _constant(item.default)
    return Record(owner, candidate, additions)


def prepare_records(
    module: ModuleType, before: Layout, after: Layout, postponed: bool
) -> tuple[list[Record], dict[str, type]]:
    previous = {n.name: n for n in before.startup.body if isinstance(n, ast.ClassDef)}
    edits = []
    added: dict[str, type] = {}
    scope = vars(module).copy()
    for name in after.functions.keys() | after.constants.keys():
        scope[name] = MISSING
    for name, ref in after.imports.items():
        if name in before.imports and before.imports[name] == ref:
            continue
        if ref.source == "dataclasses":
            scope[name] = vars(dataclasses).get(ref.member, MISSING) if ref.member else dataclasses
        else:
            scope[name] = MISSING
    retained = []
    for node in after.startup.body:
        if not isinstance(node, ast.ClassDef) or not node.decorator_list:
            retained.append(node)
            continue
        old = previous.get(node.name)
        if old is not None and ast.dump(old) == ast.dump(node):
            retained.append(node)
            continue
        _check_members(node, after)
        if old is None:
            if node.name in scope or node.name in after.constants or node.name in after.functions:
                raise RestartRequired
            added[node.name] = scope[node.name] = _build(module, node, scope, postponed, {})
            continue
        if ast.get_docstring(old, clean=False) != ast.get_docstring(node, clean=False):
            raise RestartRequired
        edits.append(_prepare_record(module, old, node, scope, postponed))
        # Keep each declaration's position in the startup comparison.
        retained.append(old)
    after.startup.body = retained
    return edits, added
