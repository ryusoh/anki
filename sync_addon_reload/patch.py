"""Prepare compatible edits across one add-on before touching its live callbacks."""

from __future__ import annotations
import __future__

import ast
import builtins
import gc
import importlib
import importlib.util
import sys
from collections import defaultdict
from copy import copy
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FunctionType, ModuleType
from typing import Any

from .overrides import Installed, Key, override_methods
from .record_calls import check_callers
from .records import Record, complete_records, has_record_methods, prepare_records, switch_parents
from .registrations import Hook, executing, register, startup_changes
from .signatures import check_signature, default_expressions, live_defaults
from .state import (
    Factory,
    Migration,
    RestartRequired,
    helper_factory,
    literal,
    plain_class,
    prepare_instances,
)

_REMOVED = object()
_INITIALIZERS = {"__new__", "__init__", "__post_init__", "__init_subclass__"}


@dataclass(frozen=True)
class Import:
    source: str
    member: str | None = None
    submodules: tuple[str, ...] = ()


def _names(tree: ast.AST) -> set[str]:
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def _header(node: ast.FunctionDef) -> ast.FunctionDef:
    header = copy(node)
    header.body = []
    return header


@dataclass
class Layout:
    startup: ast.Module
    initializers: dict[str, ast.FunctionDef] = field(default_factory=dict)
    functions: dict[str, ast.FunctionDef] = field(default_factory=dict)
    imports: dict[str, Import] = field(default_factory=dict)
    constants: dict[str, ast.expr] = field(default_factory=dict)
    annotations: dict[str, ast.expr] = field(default_factory=dict)

    @classmethod
    def parse(cls, module: ModuleType, source: bytes) -> Layout:
        tree = ast.parse(source)
        layout = cls(tree)
        startup = []
        for node in tree.body:
            if layout.collect_import(module, node) or layout.collect_constant(node):
                continue
            if isinstance(node, ast.FunctionDef) and not node.decorator_list:
                layout.collect_function(node.name, node)
                continue
            if isinstance(node, ast.ClassDef) and (
                not node.decorator_list or has_record_methods(module, node)
            ):
                for method in node.body.copy():
                    if not isinstance(method, ast.FunctionDef) or method.decorator_list:
                        continue
                    if node.decorator_list and method.name.startswith("__"):
                        continue
                    if method.name == "__init__" and node.name not in layout.initializers:
                        layout.initializers[node.name] = method
                    if method.name in _INITIALIZERS:
                        continue
                    layout.collect_function(node.name + "." + method.name, method)
                    node.body.remove(method)
            startup.append(node)
        if layout.imports.keys() & layout.constants.keys() or layout.functions.keys() & (
            layout.imports.keys() | layout.constants.keys()
        ):
            raise RestartRequired
        tree.body = startup
        return layout

    def collect_import(self, module: ModuleType, node: ast.stmt) -> bool:
        if isinstance(node, ast.Import):
            for alias in node.names:
                self._collect_module(alias)
            return True
        if not isinstance(node, ast.ImportFrom) or node.module == "__future__":
            return False
        if any(alias.name == "*" for alias in node.names):
            return False
        source = importlib.util.resolve_name(
            "." * node.level + (node.module or ""), module.__package__
        )
        for alias in node.names:
            name = alias.asname or alias.name
            ref = Import(source, alias.name)
            if name in self.imports and self.imports[name] != ref:
                raise RestartRequired
            self.imports[name] = ref
        return True

    def _collect_module(self, alias: ast.alias) -> None:
        root, dot, _ = alias.name.partition(".")
        name = alias.asname or root
        source = alias.name if alias.asname else root
        previous = self.imports.get(name, Import(source))
        if previous.source != source or previous.member is not None:
            raise RestartRequired
        # import a.b and import a.c bind the same name but load both children.
        if dot and not alias.asname:
            previous = Import(source, submodules=(*previous.submodules, alias.name))
        self.imports[name] = previous

    def _state_value(self, module: ModuleType, name: str, value: ast.expr) -> ast.expr:
        occupied = vars(module).keys() | self.imports.keys() | self.functions.keys()
        if (
            name.startswith("__")
            or name in occupied
            or name in vars(module).get("__annotations__", {})
            or name in vars(builtins)
            or name in self.constants
        ):
            raise RestartRequired
        if not isinstance(value, ast.Call):
            if any(isinstance(n, ast.Call) for n in ast.walk(value)):
                raise RestartRequired
            return value

        # Empty builtins can be initialized without calling add-on code.
        empty = {"list": "[]", "dict": "{}", "tuple": "()", "set": "set()"}
        if not isinstance(value.func, ast.Name) or value.args or value.keywords:
            raise RestartRequired
        factory = value.func.id
        if factory not in empty or factory in occupied:
            raise RestartRequired
        return ast.parse(empty[factory], mode="eval").body

    def collect_constant(self, node: ast.stmt, *, adding: ModuleType | None = None) -> bool:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target = node.target
        else:
            return False
        if not isinstance(target, ast.Name) or node.value is None:
            return False
        value = node.value
        if adding is None and not target.id.isupper():
            return False
        try:
            if adding is not None:
                value = self._state_value(adding, target.id, value)
            literal(value)
        except RestartRequired:
            return False
        self.constants[target.id] = value
        if isinstance(node, ast.AnnAssign):
            self.annotations[target.id] = node.annotation
        return True

    def collect_function(self, name: str, node: ast.FunctionDef) -> None:
        if name in self.functions:
            raise RestartRequired
        self.functions[name] = node


def _definition(code: CodeType, name: str) -> CodeType:
    matches = [c for c in code.co_consts if isinstance(c, CodeType) and c.co_name == name]
    if len(matches) != 1:
        raise RestartRequired
    return matches[0]


def _live_function(module: ModuleType, name: str) -> FunctionType:
    owner, _, member = name.rpartition(".")
    namespace = vars(module)[owner] if owner else module
    function = vars(namespace).get(member)
    if (
        not isinstance(function, FunctionType)
        or function.__globals__ is not vars(module)
        or function.__qualname__ != name
        or function.__code__.co_name != member
    ):
        raise RestartRequired
    return function


def _menu_setup(node: ast.FunctionDef) -> str:
    """Only the body of the installed AwesomeTTS title callback can change."""
    setup = copy(node)
    setup.body = [
        (
            _header(stmt)
            if isinstance(stmt, ast.FunctionDef) and stmt.name == "update_title_wrapper"
            else stmt
        )
        for stmt in node.body
    ]
    return ast.dump(setup)


def _title_callback(factory: FunctionType, replacement: CodeType) -> tuple[FunctionType, CodeType]:
    # Anki's wrap() retains the nested function, not a reference to its factory.
    old = _definition(factory.__code__, "update_title_wrapper")
    new = _definition(replacement, "update_title_wrapper")
    if old.co_freevars or new.co_freevars or old.co_flags != new.co_flags:
        raise RestartRequired
    matches = [
        fn
        for fn in gc.get_referrers(old)
        if isinstance(fn, FunctionType)
        and fn.__code__ is old
        and fn.__globals__ is factory.__globals__
    ]
    if len(matches) != 1 or executing(matches[0]):
        raise RestartRequired
    return matches[0], new


def _value(expr: ast.expr, scope: dict[str, Any], bindings: dict[Key, Any]) -> Any:
    """Read literal values and direct references without evaluating expressions."""
    if isinstance(expr, ast.Name):
        if expr.id in scope:
            return scope[expr.id]
        if expr.id in vars(builtins):
            return vars(builtins)[expr.id]
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        target = scope.get(expr.value.id)
        if isinstance(target, ModuleType):
            value = bindings.get((target, expr.attr), vars(target).get(expr.attr, _REMOVED))
            if value is not _REMOVED:
                return value
    return literal(expr)


def _annotations(node: ast.FunctionDef) -> dict[str, ast.expr]:
    args = node.args
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    result = {arg.arg: arg.annotation for arg in params if arg and arg.annotation}
    if node.returns:
        result["return"] = node.returns
    return result


@dataclass
class PackagePatch:
    package: ModuleType
    installed: dict[Key, Installed] = field(default_factory=dict)
    overrides: list[tuple[ModuleType, ast.stmt, bool]] = field(default_factory=list)
    records: list[Record] = field(default_factory=list)
    hooks: list[Hook] = field(default_factory=list)
    migrations: list[Migration] = field(default_factory=list)
    codes: dict[FunctionType, CodeType] = field(default_factory=dict)
    bindings: dict[Key, Any] = field(default_factory=dict)
    imports: dict[Key, Import] = field(default_factory=dict)
    layouts: dict[ModuleType, Layout] = field(default_factory=dict)
    added: dict[str, ModuleType] = field(default_factory=dict)
    added_sources: dict[Path, bytes] = field(default_factory=dict)
    new_annotations: dict[ModuleType, dict[str, ast.expr]] = field(default_factory=dict)
    postponed: set[ModuleType] = field(default_factory=set)
    signatures: dict[Key, ast.FunctionDef] = field(default_factory=dict)
    annotations: dict[FunctionType, dict[str, Any]] = field(default_factory=dict)
    defaults: dict[FunctionType, tuple[tuple[Any, ...], dict[str, Any]]] = field(
        default_factory=dict
    )

    def prepare(self, module: ModuleType, old: bytes, new: bytes) -> None:
        code = compile(new, str(module.__file__), "exec", dont_inherit=True)
        before = Layout.parse(module, old)
        after = self.layouts[module] = Layout.parse(module, new)
        # Only fresh names can become state. Leave earlier initializers in
        # the startup comparison so a later Sync cannot reset a live value.
        after.startup.body = [
            node for node in after.startup.body if not after.collect_constant(node, adding=module)
        ]
        for name, init in after.initializers.items():
            previous = before.initializers.get(name)
            if previous and ast.dump(previous) != ast.dump(init):
                self.migrations.append(Migration.plan(vars(module)[name], previous, init))
                self._replace_body(module, name + ".__init__", code)
                # The startup comparison still checks the signature and the rest of the class.
                init.body = previous.body
        records, added = prepare_records(
            module, before, after, bool(code.co_flags & __future__.annotations.compiler_flag)
        )
        self.records.extend(records)
        for name, cls in added.items():
            self.bindings[module, name] = cls
        for node, later, removing in startup_changes(before.startup, after.startup):
            if isinstance(node, ast.Expr):
                self.hooks.append(Hook.parse(module, node, later, removing))
            elif isinstance(node, ast.If) or (
                isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Attribute)
            ):
                self.overrides.append((module, node, removing))
            else:
                raise RestartRequired
        self._compare(module, before, after, code, new)

    def _compare(
        self, module: ModuleType, before: Layout, after: Layout, code: CodeType, source: bytes
    ) -> None:
        if code.co_flags & __future__.annotations.compiler_flag:
            self.postponed.add(module)
        for name, annotation in before.annotations.items():
            if name not in after.annotations or ast.dump(annotation) != ast.dump(
                after.annotations[name]
            ):
                raise RestartRequired
        self.new_annotations[module] = {
            key: expr for key, expr in after.annotations.items() if key not in before.annotations
        }
        self._prepare_constants(module, before, after)
        self._prepare_imports(module, before, after, source)
        self._prepare_functions(module, before, after, code)

    def _prepare_constants(self, module: ModuleType, before: Layout, after: Layout) -> None:
        if before.constants.keys() - after.constants.keys():
            raise RestartRequired
        for name, node in after.constants.items():
            old = before.constants.get(name)
            if old and ast.dump(old) == ast.dump(node):
                continue
            if old and vars(module).get(name) != literal(old):
                raise RestartRequired
            if not old and name in vars(module):
                raise RestartRequired
            self.bindings[module, name] = literal(node)

    def _prepare_imports(
        self, module: ModuleType, before: Layout, after: Layout, new: bytes
    ) -> None:
        for name in before.imports.keys() | after.imports.keys():
            if before.imports.get(name) == after.imports.get(name):
                continue
            if name not in before.imports and name in vars(module):
                raise RestartRequired
            if name in after.imports:
                self.imports[module, name] = after.imports[name]
            else:
                if name in _names(ast.parse(new)):
                    raise RestartRequired
                self.bindings[module, name] = _REMOVED

    def _prepare_functions(
        self, module: ModuleType, before: Layout, after: Layout, code: CodeType
    ) -> None:
        if before.functions.keys() - after.functions.keys():
            raise RestartRequired
        startup_calls = {
            node.func.id
            for node in ast.walk(after.startup)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        for name, node in after.functions.items():
            previous = before.functions.get(name)
            if previous is None:
                if name in vars(module) or getattr(node, "type_params", None):
                    raise RestartRequired
                self._add_function(module, name, code)
                continue
            if ast.dump(previous) == ast.dump(node):
                continue
            if name in startup_calls:
                raise RestartRequired
            if module.__name__ == "awesome_tts.awesometts" and name == "browser_menus":
                if _menu_setup(previous) != _menu_setup(node):
                    raise RestartRequired
                factory = _live_function(module, name)
                callback, body = _title_callback(factory, _definition(code, name))
                self.codes[callback] = body
            if ast.dump(_header(previous)) != ast.dump(_header(node)):
                if node.name.startswith("__") or getattr(node, "type_params", None):
                    raise RestartRequired
                check_signature(previous.args, node.args, _live_function(module, name))
                self.signatures[module, name] = previous
            self._replace_body(module, name, code)

    def _add_function(self, module: ModuleType, name: str, code: CodeType) -> None:
        owner, _, member = name.rpartition(".")
        if owner:
            cls = vars(module)[owner]
            plain_class(cls)
            if (
                cls.__module__ != module.__name__
                or cls.__qualname__ != owner
                or type.__subclasses__(cls)
                or member.startswith("__")
                or member in vars(cls)
                or member in vars(cls).get("__dataclass_fields__", {})
            ):
                raise RestartRequired
            code = _definition(code, owner)
        body = _definition(code, member)
        if body.co_freevars:
            raise RestartRequired
        function = FunctionType(body, vars(module), member)
        function.__qualname__ = name
        self.bindings[module, name] = function

    def _replace_body(self, module: ModuleType, name: str, code: CodeType) -> None:
        owner, _, member = name.rpartition(".")
        replacement = _definition(_definition(code, owner) if owner else code, member)
        function = _live_function(module, name)
        if (
            function.__code__.co_flags != replacement.co_flags
            or function.__code__.co_freevars != replacement.co_freevars
        ):
            raise RestartRequired
        self.codes[function] = replacement

    def _follow_aliases(self, sources: dict[ModuleType, bytes]) -> None:
        # A from-import copies the object, so unchanged consumers need rebinding too.
        consumers: dict[Key, list[Key]] = defaultdict(list)
        for module, source in sources.items():
            if module not in self.layouts:
                self.layouts[module] = Layout.parse(module, source)
            for name, ref in self.layouts[module].imports.items():
                origin = sys.modules.get(ref.source)
                if ref.member and origin in sources:
                    consumers[origin, ref.member].append((module, name))
        pending = list(self.bindings) + list(self.imports)
        while pending:
            key = pending.pop()
            for alias in consumers[key]:
                if alias not in self.imports and alias not in self.bindings:
                    module, name = alias
                    self.imports[alias] = self.layouts[module].imports[name]
                    pending.append(alias)

    def _resolve(self, key: Key, resolving: set[Key]) -> Any:
        if key in resolving:
            raise RestartRequired
        ref = self.imports[key]
        target = self._module(ref.source)
        if ref.member is None:
            for child in ref.submodules:
                self._module(child)
            value = target
        elif (target, ref.member) != key and (target, ref.member) in self.imports:
            value = self._resolve((target, ref.member), resolving | {key})
        elif (target, ref.member) in self.bindings:
            value = self.bindings[target, ref.member]
        else:
            try:
                value = getattr(target, ref.member)
            except AttributeError:
                if not hasattr(target, "__path__"):
                    raise
                value = self._module(f"{ref.source}.{ref.member}")
        if value is _REMOVED:
            raise RestartRequired
        self.bindings[key] = value
        del self.imports[key]
        return value

    def _module(self, name: str) -> ModuleType:
        if name in self.added:
            return self.added[name]
        if name in sys.modules:
            return importlib.import_module(name)
        root = Path(str(self.package.__file__)).resolve().parent
        top = name.partition(".")[0]
        if top != self.package.__name__:
            if (root.parent / top / "__init__.py").exists():
                raise RestartRequired
            return importlib.import_module(name)

        # A new sibling is staged without running its module body or exposing a
        # partially initialized module through sys.modules.
        parent_name, _, member = name.rpartition(".")
        parent = sys.modules.get(parent_name)
        path = (root / Path(*name.split(".")[1:])).with_suffix(".py").resolve()
        if not parent or member in vars(parent) or not path.is_relative_to(root):
            raise RestartRequired
        module = self._stage_module(name, path)
        self.bindings[parent, member] = module
        return module

    def _stage_module(self, name: str, path: Path) -> ModuleType:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None:
            raise RestartRequired
        module = importlib.util.module_from_spec(spec)
        # Python 3.9 reads builtins from the module globals when a function runs.
        vars(module)["__builtins__"] = vars(builtins)
        source = path.read_bytes()
        code = compile(source, str(path), "exec", dont_inherit=True)
        layout = Layout.parse(module, source)
        for node in layout.startup.body:
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                module.__doc__ = ast.get_docstring(layout.startup)
                continue
            raise RestartRequired
        empty = Layout(ast.Module(body=[], type_ignores=[]))
        self._compare(module, empty, layout, code, source)
        self.added_sources[path] = source
        self.layouts[module] = layout
        self.added[name] = module
        return module

    def _affected(self, module: ModuleType, tree: ast.AST) -> bool:
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and (module, node.id) in self.bindings:
                return True
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                target = vars(module).get(node.value.id)
                if isinstance(target, ModuleType) and (target, node.attr) in self.bindings:
                    return True
            if isinstance(node, ast.ImportFrom) and node.names[0].name == "*":
                source = importlib.util.resolve_name(
                    "." * node.level + (node.module or ""), module.__package__
                )
                if any(origin.__name__ == source for origin, _ in self.bindings):
                    return True
        return False

    def _prepare_defaults(
        self, module: ModuleType, layout: Layout, changes: dict[str, Any]
    ) -> None:
        scope = {**vars(module), **changes}

        def annotation(expr: ast.expr) -> Any:
            return (
                ast.unparse(expr)
                if module in self.postponed
                else _value(expr, scope, self.bindings)
            )

        if additions := self.new_annotations.get(module):
            hints = dict(vars(module).get("__annotations__", {}))
            hints.update({key: annotation(expr) for key, expr in additions.items()})
            self.bindings[module, "__annotations__"] = hints
        for name, node in layout.functions.items():
            new = name in changes
            previous = self.signatures.get((module, name))
            if not new and not previous and not self._affected(module, _header(node)):
                continue
            owner = name.rpartition(".")[0]
            if owner and _names(_header(node)) & vars(vars(module)[owner]).keys():
                # A class body can resolve a different value than the module.
                raise RestartRequired
            function = changes[name] if new else _live_function(module, name)
            if new or previous:
                self.annotations[function] = {
                    k: annotation(v) for k, v in _annotations(node).items()
                }
            elif any(self._affected(module, expr) for expr in _annotations(node).values()):
                raise RestartRequired
            old = None if new else (previous or node).args
            self._set_defaults(module, function, node.args, scope, old)

    def _set_defaults(
        self,
        module: ModuleType,
        function: FunctionType,
        args: ast.arguments,
        scope: dict[str, Any],
        old: ast.arguments | None,
    ) -> None:
        existing = live_defaults(function)
        before = default_expressions(old) if old else {}
        values = {}
        for name, expr in default_expressions(args).items():
            if (
                name in before
                and ast.dump(before[name]) == ast.dump(expr)
                and not self._affected(module, expr)
            ):
                values[name] = existing[name]
            else:
                values[name] = _value(expr, scope, self.bindings)
        keywords = {arg.arg: values.pop(arg.arg) for arg in args.kwonlyargs if arg.arg in values}
        self.defaults[function] = (tuple(values.values()), keywords)

    def _resolve_bindings(self, sources: dict[ModuleType, bytes]) -> None:
        self._follow_aliases(sources)
        while self.imports:
            self._resolve(next(iter(self.imports)), set())
        for module, layout in self.layouts.items():
            changes = {key: val for (m, key), val in self.bindings.items() if m is module}
            if self._affected(module, layout.startup):
                raise RestartRequired
            self._prepare_defaults(module, layout, changes)

    def _helper(self, owner: type, name: str) -> Factory:
        module = sys.modules[owner.__module__]
        init = _live_function(module, owner.__name__ + ".__init__")
        if name in self.codes[init].co_varnames:
            raise RestartRequired
        cls = self.bindings.get((module, name), vars(module).get(name, vars(builtins).get(name)))
        if cls is list or cls is dict or cls is set or cls is tuple:
            return cls
        if type(cls) is not type:
            raise RestartRequired
        source = sys.modules.get(cls.__module__)
        if source not in self.layouts or vars(source).get(cls.__name__) is not cls:
            raise RestartRequired
        definition = self.layouts[source].initializers.get(cls.__name__)
        if not definition or _live_function(source, cls.__name__ + ".__init__") in self.codes:
            raise RestartRequired
        return helper_factory(cls, definition)

    def apply(self, sources: dict[ModuleType, bytes]) -> bool:
        if self.imports or self.bindings or self.migrations or self.signatures:
            self._resolve_bindings(sources)

        factories = {
            id(plan.cls): plan.factories(self._helper) for plan in self.migrations if plan.fields
        }
        complete_records(self.records, sources)
        if self.records:
            added_modules = {
                module: self.added_sources[Path(str(module.__file__))]
                for module in self.added.values()
            }
            check_callers(self.records, {**sources, **added_modules})
        removals = {}
        for record in self.records:
            if added := record.additions():
                factories[id(record.owner)] = added
            if removed := record.removals():
                removals[id(record.owner)] = removed
        pending = prepare_instances(factories, removals)
        with switch_parents(self.records), override_methods(self, sources, _REMOVED):
            register(self.hooks, self.bindings, self.codes, self.defaults)
        for state, additions, discarded in pending:
            for name in discarded:
                del state[name]
            state.update(additions)
        for record in self.records:
            record.apply()
        sys.modules.update(self.added)
        for (module, name), value in self.bindings.items():
            if value is _REMOVED:
                vars(module).pop(name, None)
            elif "." in name:
                owner, member = name.split(".")
                setattr(vars(module)[owner], member, value)
            else:
                vars(module)[name] = value
        for function, (defaults, keywords) in self.defaults.items():
            function.__defaults__ = defaults or None
            function.__kwdefaults__ = keywords or None
        for function, hints in self.annotations.items():
            function.__annotations__ = hints
        for function, code in self.codes.items():
            function.__code__ = code
        return bool(self.bindings or self.codes or self.hooks or self.records or self.overrides)
