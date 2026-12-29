"""Stage compatible data fields and generated methods on a temporary class."""

from __future__ import annotations

import ast
import builtins
import dataclasses
from contextlib import contextmanager
from copy import copy
from dataclasses import MISSING, Field, dataclass, fields
from types import FunctionType, GenericAlias, ModuleType
from typing import TYPE_CHECKING, Any, Iterator

from .state import Factory, RestartRequired, literal, plain_class

if TYPE_CHECKING:
    from .patch import Layout

GENERATED_METHODS = ("__init__", "__repr__", "__eq__")
_GENERATED = (
    "__doc__",
    "__annotations__",
    "__dataclass_fields__",
    *GENERATED_METHODS,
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


def _parent(owner: type) -> type:
    if type(owner) is not type or len(owner.__bases__) != 1:
        raise RestartRequired
    return owner.__bases__[0]


def _plain_default(value: Any) -> bool:
    # The decorator can call __set_name__ and format a default in the class docstring.
    if type(value) is tuple:
        return all(_plain_default(part) for part in value)
    return (
        value is MISSING
        or value is None
        or any(type(value) is cls for cls in (int, str, bytes, bool, float, complex))
    )


def _check_fields(owner: type, base: type) -> None:
    namespace = vars(owner)
    inherited = {} if base is object else vars(base).get("__dataclass_fields__")
    own = namespace.get("__annotations__", {})
    if inherited is None or [f.name for f in fields(owner)] != [*inherited, *own]:
        raise RestartRequired
    for item in fields(owner):
        if type(item) is not Field or not item.init or getattr(item, "kw_only", False):
            raise RestartRequired
        if not _plain_default(item.default):
            raise RestartRequired
        if item.name in inherited:
            if item is not inherited[item.name] or item.name in namespace:
                raise RestartRequired
        elif namespace.get(item.name, MISSING) is not item.default:
            raise RestartRequired


def _check_class(owner: type) -> None:
    base = _parent(owner)
    plain_class(owner, base)
    namespace = vars(owner)
    params = namespace.get("__dataclass_params__")
    if (
        not params
        or params.frozen
        or params.order
        or "__dataclass_fields__" not in namespace
        or "__post_init__" in namespace
        or "__init_subclass__" in namespace
        or namespace.get("__hash__") is not None
    ):
        raise RestartRequired
    _check_fields(owner, base)
    for name in GENERATED_METHODS:
        func = vars(owner).get(name)
        if name == "__repr__":
            func = getattr(func, "__wrapped__", None)
        if not isinstance(func, FunctionType) or func.__code__.co_filename != "<string>":
            raise RestartRequired


def _frozen(node: ast.ClassDef, scope: dict[str, Any]) -> bool:
    if (
        len(node.bases) > 1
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
    previous: dict[str, Any],
) -> type:
    frozen = _frozen(node, scope)
    declarations = _declarations(node)
    hints: dict[str, Any] = {}
    namespace: dict[str, Any] = {
        "__module__": module.__name__,
        "__annotations__": hints,
        "__doc__": ast.get_docstring(node, clean=False),
    }
    for name, stmt in declarations.items():
        if name in previous:
            hints[name] = previous[name]
        else:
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
    parent: type

    def additions(self) -> dict[str, Factory]:
        old = vars(self.owner)["__dataclass_fields__"]
        additions = {}
        for item in fields(self.candidate):
            if item.name in old:
                continue
            if any(item.name in vars(cls) for cls in self.owner.__mro__):
                raise RestartRequired
            if item.default_factory is not MISSING:
                additions[item.name] = item.default_factory
            elif item.default is not MISSING:
                additions[item.name] = _constant(item.default)
            else:
                raise RestartRequired
        return additions

    def removals(self) -> dict[str, Field[Any]]:
        new = vars(self.candidate)["__dataclass_fields__"]
        return {f.name: f for f in fields(self.owner) if f.name not in new}

    def apply(self) -> None:
        namespace = vars(self.candidate)
        names = (
            vars(self.owner).get("__annotations__", {}).keys() | namespace["__annotations__"].keys()
        )
        for name in (*_GENERATED, *names):
            if name in namespace:
                setattr(self.owner, name, namespace[name])
            elif name in vars(self.owner):
                delattr(self.owner, name)
        # A temporary class can survive until cyclic GC. Transfer its generated
        # methods so it cannot look like a retained callback on the next Sync.
        for name in GENERATED_METHODS:
            delattr(self.candidate, name)


def _inherit(record: Record, base: type, node: ast.ClassDef) -> type:
    # Rebuild generated methods from the parent's staged fields. A temporary
    # subclass of the live base would be visible through __subclasses__.
    local = vars(record.candidate)
    hints = local.get("__annotations__", {})
    inherited = vars(base)["__dataclass_fields__"]
    if inherited.keys() & hints.keys():
        raise RestartRequired
    for name in inherited:
        if name in vars(record.owner):
            raise RestartRequired
    shadow = type(
        base.__name__,
        (),
        {
            "__dataclass_fields__": inherited,
            "__dataclass_params__": vars(base)["__dataclass_params__"],
        },
    )
    namespace = {
        "__module__": record.owner.__module__,
        "__annotations__": hints,
        "__doc__": ast.get_docstring(node, clean=False),
    }
    # Reuse unchanged declarations, including factories, without calling them.
    for name in hints:
        namespace[name] = copy(local["__dataclass_fields__"][name])
    try:
        candidate: type = dataclass(type(record.owner.__name__, (shadow,), namespace))
    except (TypeError, ValueError):
        raise RestartRequired from None
    if [f.name for f in fields(candidate)] != [*inherited, *hints]:
        raise RestartRequired
    return candidate


def _check_switch(record: Record, plans: dict[type, Record]) -> None:
    """Only leaf classes can move between two unchanged, data-only roots."""
    owner = record.owner
    if type.__subclasses__(owner):
        raise RestartRequired
    old, new = _parent(owner), record.parent
    for base in (old, new):
        if _parent(base) is not object or base in plans or base.__module__ != owner.__module__:
            raise RestartRequired
        _check_class(base)
        allowed = {
            *_GENERATED,
            "__module__",
            "__dict__",
            "__weakref__",
            "__hash__",
            "__dataclass_params__",
            "__replace__",
            "__firstlineno__",
            "__static_attributes__",
        }
        if vars(base).keys() - allowed - vars(base)["__dataclass_fields__"].keys():
            raise RestartRequired
    before, after = fields(old), fields(new)
    if len(before) != len(after):
        raise RestartRequired
    for a, b in zip(before, after):
        if a.name != b.name or (
            a.type is not b.type
            and not (type(a.type) is str and type(b.type) is str and a.type == b.type)
        ):
            raise RestartRequired
        if a.default is not MISSING or a.default_factory is not MISSING:
            if b.default is MISSING and b.default_factory is MISSING:
                raise RestartRequired


@contextmanager
def switch_parents(records: list[Record]) -> Iterator[None]:
    switched = []
    try:
        for record in records:
            owner = record.owner
            if record.parent is not _parent(owner):
                original = owner.__bases__
                try:
                    owner.__bases__ = (record.parent,)
                except TypeError:
                    raise RestartRequired from None
                switched.append((owner, original))
        yield
    except BaseException:
        for owner, original in reversed(switched):
            owner.__bases__ = original
        raise


def complete_records(records: list[Record], sources: dict[ModuleType, bytes]) -> None:
    """Stage every affected descendant, including those in unchanged files."""
    if not records:
        return
    modules = {m.__name__: m for m in sources}
    plans = {r.owner: r for r in records}
    if len(plans) != len(records):
        raise RestartRequired
    pending = list(plans)
    while pending:
        owner = pending.pop()
        for cls in owner.__mro__[:-1]:
            module = modules.get(cls.__module__)
            if module is None or vars(module).get(cls.__qualname__) is not cls:
                raise RestartRequired
            _check_class(cls)
        for child in type.__subclasses__(owner):
            if type(child) is not type:
                raise RestartRequired
            if child not in plans:
                plans[child] = Record(child, child, _parent(child))
                pending.append(child)
    records[:] = sorted(plans.values(), key=lambda r: len(r.owner.__mro__))
    definitions: dict[ModuleType, dict[str, ast.ClassDef]] = {}
    for record in records:
        parent = record.parent
        if parent is object:
            continue
        module = modules[record.owner.__module__]
        if module not in definitions:
            definitions[module] = {
                n.name: n for n in ast.parse(sources[module]).body if isinstance(n, ast.ClassDef)
            }
        node = definitions[module].get(record.owner.__name__)
        if node is None or (record.owner is record.candidate and _frozen(node, vars(module))):
            raise RestartRequired
        if parent is not _parent(record.owner):
            _check_switch(record, plans)
            target = definitions[module].get(parent.__name__)
            if (
                target is None
                or target.lineno >= node.lineno
                or vars(module).get(parent.__qualname__) is not parent
            ):
                raise RestartRequired
        base = plans[parent].candidate if parent in plans else parent
        record.candidate = _inherit(record, base, node)


def _prepare_record(
    module: ModuleType,
    before: ast.ClassDef,
    after: ast.ClassDef,
    scope: dict[str, Any],
    postponed: bool,
) -> Record:
    owner = vars(module).get(before.name)
    if (
        type(owner) is not type
        or owner.__module__ != module.__name__
        or owner.__qualname__ != before.name
    ):
        raise RestartRequired
    _check_class(owner)
    old_parent = _reference(before.bases[0], vars(module)) if before.bases else object
    parent = _reference(after.bases[0], scope) if after.bases else object
    if old_parent is not _parent(owner) or type(parent) is not type:
        raise RestartRequired
    if _frozen(before, vars(module)) or _frozen(after, scope):
        raise RestartRequired
    old = _declarations(before)
    new = _declarations(after)
    hints = vars(owner).get("__annotations__", {})
    if list(hints) != list(old):
        raise RestartRequired
    for name, stmt in old.items():
        if stmt.value is not None:
            _default(stmt.value, vars(module))
        if name not in new:
            continue
        if ast.dump(stmt.annotation) != ast.dump(new[name].annotation):
            raise RestartRequired
        if stmt.value is not None and new[name].value is None:
            raise RestartRequired
    candidate = _build(module, after, scope, postponed, hints)
    return Record(owner, candidate, parent)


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
            if (
                node.bases
                or node.name in scope
                or node.name in after.constants
                or node.name in after.functions
            ):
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
