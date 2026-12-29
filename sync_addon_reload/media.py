"""Stage Broken Media Cleanup's private parser modules as one generation."""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from importlib.util import module_from_spec, spec_from_file_location
from inspect import isabstract, signature
from pathlib import Path
from types import FunctionType, ModuleType

from .patch import Layout, PackagePatch
from .record_calls import _check_active
from .self_update import _Loader
from .state import RestartRequired, literal

_HELPERS = ("empty_markup", "references", "missing_media", "notes")
_IMPORTS = {
    "__future__": "annotations",
    "abc": "ABC abstractmethod",
    "anki": "errors",
    "collections": "Counter",
    "dataclasses": "dataclass field",
    "html": "escape unescape",
    "html.parser": "HTMLParser",
    "pathlib": "Path",
    "threading": "Event",
    "typing": "Any",
    "unicodedata": "normalize",
    "urllib.parse": "quote unquote",
    ".cleanup": "Scan is_media_name move_to_trash",
    ".duplicates": "DuplicatePlan",
    ".empty_markup": "GAP VOID_TAGS prune_empty_markup field_has_content",
    ".missing_media": "absent",
    ".references": "redirect_references remove_duplicate_references remove_references",
    ".unused_media": "Unused",
}
_BASES = {
    "_MediaParser": ("HTMLParser", "ABC"),
    "_References": ("_MediaParser",),
    "_Repeated": ("_MediaParser",),
    "_Layout": ("HTMLParser",),
    "_FieldContent": ("HTMLParser",),
}


class CleanupBusy(Exception):
    """A later manual Sync can retry once the active operation has finished."""


def parser_changed(previous: dict[Path, bytes], sources: dict[Path, bytes]) -> bool:
    def classes(source: bytes) -> list[str]:
        return [ast.dump(n) for n in ast.parse(source).body if isinstance(n, ast.ClassDef)]

    return any(
        path.name in {"references.py", "empty_markup.py"}
        and path in previous
        and previous[path] != source
        and classes(previous[path]) != classes(source)
        for path, source in sources.items()
    )


def _constant(expr: ast.expr) -> None:
    """Allow parser tables and compiled patterns, without arbitrary initializers."""
    if isinstance(expr, ast.BinOp):
        left = ast.unparse(expr.left)
        if left == "_BLOCK" and isinstance(expr.op, ast.BitOr):
            return _constant(expr.right)
        if left == "HTMLParser.CDATA_CONTENT_ELEMENTS" and isinstance(expr.op, ast.Add):
            literal(expr.right)
            return
    if not isinstance(expr, ast.Call):
        literal(expr)
        return
    _table(expr)


def _table(expr: ast.Call) -> None:
    if expr.keywords or not expr.args:
        raise RestartRequired
    first = expr.args[0]
    if ast.unparse(expr.func) == "re.compile" and isinstance(first, ast.Constant):
        if all(ast.unparse(arg) in {"re.I", "re.IGNORECASE"} for arg in expr.args[1:]):
            return
    if ast.unparse(expr.func) == "frozenset" and len(expr.args) == 1:
        if (
            isinstance(first, ast.Call)
            and not first.args
            and not first.keywords
            and isinstance(first.func, ast.Attribute)
            and first.func.attr == "split"
            and isinstance(first.func.value, ast.Constant)
        ):
            return
    raise RestartRequired


def _function(node: ast.FunctionDef, owner: str) -> None:
    # These bindings are used at definition time, before any parser is called.
    if (node.name.startswith("__") and node.name != "__init__") or node.name in {
        "frozenset",
        "set",
        "dict",
        "list",
        "dataclass",
        "field",
        "abstractmethod",
        "HTMLParser",
        "ABC",
        "_MediaParser",
        "re",
    }:
        raise RestartRequired
    decorators = [ast.unparse(d) for d in node.decorator_list]
    if decorators and (owner != "_MediaParser" or decorators != ["abstractmethod"]):
        raise RestartRequired
    for default in (*node.args.defaults, *node.args.kw_defaults):
        if default is not None and not isinstance(default, ast.Constant):
            raise RestartRequired


def _class(node: ast.ClassDef) -> None:
    bases = tuple(ast.unparse(base) for base in node.bases)
    decorators = [ast.unparse(d) for d in node.decorator_list]
    if node.name in {"ReferenceScan", "_Element"}:
        if bases or decorators != ["dataclass"]:
            raise RestartRequired
    elif decorators or bases != _BASES.get(node.name):
        raise RestartRequired
    for stmt in node.body:
        _definition(stmt, node.name)


def _definition(node: ast.stmt, owner: str = "") -> None:
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return
    if isinstance(node, ast.FunctionDef):
        return _function(node, owner)
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
        if isinstance(target, ast.Name) and (target.id.isupper() or target.id == "found"):
            return _constant(node.value)
    if isinstance(node, ast.AnnAssign) and owner in {"ReferenceScan", "_Element"}:
        if not isinstance(node.target, ast.Name) or node.target.id.startswith("__"):
            raise RestartRequired
        if node.value is None or isinstance(node.value, ast.Constant):
            return
        if ast.unparse(node.value) in {
            "field(default_factory=list)",
            "field(default_factory=dict)",
        }:
            return
    if not owner and isinstance(node, ast.ClassDef) and not node.keywords:
        return _class(node)
    raise RestartRequired


def _validate(source: bytes, available: set[str]) -> None:
    tree = ast.parse(source)
    if not any(isinstance(n, ast.ImportFrom) and n.module == "__future__" for n in tree.body):
        raise RestartRequired
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            allowed = ["os", "re", "stat"]
            if isinstance(node, ast.ImportFrom):
                if node.level and node.module not in available:
                    raise RestartRequired
                allowed = _IMPORTS.get("." * node.level + (node.module or ""), "").split()
            if any(a.asname or a.name not in allowed for a in node.names):
                raise RestartRequired
        else:
            _definition(node)


def _load(package: ModuleType, name: str, path: Path, source: bytes) -> ModuleType:
    fullname = package.__name__ + "." + name
    loader = _Loader(fullname, path, source)
    spec = spec_from_file_location(fullname, path, loader=loader)
    if spec is None:
        raise RestartRequired
    module = module_from_spec(spec)
    sys.modules[fullname] = module
    loader.exec_module(module)
    return module


def _entry(source: bytes, *, legacy: bool = False) -> bytes:
    """Leave the checked Inventory field to the scanner factory below."""
    matches = [
        n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "Inventory"
    ]
    if len(matches) != 1:
        raise RestartRequired
    node = matches[0]
    header = "@dataclass\nclass Inventory:\n    "
    tail = "\n    unused: Unused | None = None"
    allowed = {"refs: ReferenceScan = field(default_factory=ReferenceScan)"}
    if legacy:
        allowed.add("missing: dict[int, set[str]]")
    if ast.unparse(node) not in {header + declaration + tail for declaration in allowed}:
        raise RestartRequired
    lines = source.splitlines(keepends=True)
    first = node.body[0]
    if first.lineno != first.end_lineno or first.lineno == node.body[1].lineno:
        raise RestartRequired
    lines[first.lineno - 1] = b"\n"
    return b"".join(lines)


def _inventory(patch: PackagePatch, scanner: ModuleType) -> None:
    namespace = {
        "__module__": patch.package.__name__,
        "__annotations__": {"refs": "ReferenceScan", "unused": "Unused | None"},
        "refs": field(default_factory=scanner.ReferenceScan),
        "unused": None,
    }
    patch.bindings[patch.package, "Inventory"] = dataclass(type("Inventory", (), namespace))


def _check_parsers(staged: dict[str, ModuleType]) -> None:
    # HTMLParser dispatches callbacks indirectly, including handlers on the base.
    handlers = {"handle_starttag": 2, "handle_startendtag": 2, "handle_data": 1, "handle_endtag": 1}
    try:
        for module in staged.values():
            for parser in vars(module).values():
                if not isinstance(parser, type) or not issubclass(parser, HTMLParser):
                    continue
                for name, count in handlers.items():
                    signature(getattr(parser, name)).bind(*([None] * (count + 1)))
        for name in ("_References", "_Repeated"):
            cls = vars(staged["references"]).get(name)
            if not isinstance(cls, type) or not issubclass(cls, HTMLParser) or isabstract(cls):
                raise RestartRequired
            for method, count in (("_sound", 3), ("render", 1)):
                signature(getattr(cls, method)).bind(*([None] * count))
        signature(staged["missing_media"].ReferenceScan).bind()
    except (AttributeError, TypeError, ValueError):
        raise RestartRequired from None


def _check_calls(staged: dict[str, ModuleType], sources: dict[Path, bytes]) -> None:
    _check_parsers(staged)
    functions = {
        name: signature(value)
        for module in staged.values()
        for name, value in vars(module).items()
        if isinstance(value, (FunctionType, type)) and value.__module__ == module.__name__
    }
    for source in sources.values():
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in functions:
                continue
            if any(isinstance(a, ast.Starred) for a in node.args) or any(
                k.arg is None for k in node.keywords
            ):
                raise RestartRequired
            try:
                functions[node.func.id].bind(
                    *node.args, **{k.arg: k.value for k in node.keywords if k.arg}
                )
            except TypeError:
                raise RestartRequired from None


def _helpers(
    package: ModuleType, root: Path, modules: dict[Path, ModuleType], sources: dict[Path, bytes]
) -> dict[str, Path]:
    # Validate the entire import graph before exposing even the first module.
    available = {
        path.stem
        for path, module in modules.items()
        if path.stem not in _HELPERS
        and vars(package).get(path.stem) is module
        and sys.modules.get(package.__name__ + "." + path.stem) is module
    }
    helpers = {}
    for name in _HELPERS:
        path = root / (name + ".py")
        fullname = package.__name__ + "." + name
        if path not in modules:
            if name != "empty_markup" or fullname in sys.modules or name in vars(package):
                raise RestartRequired
            if not path.exists():
                continue
            if path.resolve() != path:
                raise RestartRequired
            sources[path] = path.read_bytes()
        elif (
            sys.modules.get(fullname) is not modules[path]
            or vars(package).get(name) is not modules[path]
        ):
            raise RestartRequired
        _validate(sources[path], available)
        helpers[name] = path
        available.add(name)
    return helpers


def refresh_media(
    package: ModuleType,
    modules: dict[Path, ModuleType],
    previous: dict[Path, bytes],
    sources: dict[Path, bytes],
) -> None:
    root = Path(str(package.__file__)).resolve().parent
    entry = root / "__init__.py"
    if entry not in previous or entry not in sources or not hasattr(package, "coordinator"):
        raise RestartRequired
    if package.coordinator.running is not None:
        raise CleanupBusy
    try:
        _check_active({module: sources[path] for path, module in modules.items()})
    except RestartRequired:
        raise CleanupBusy from None
    helpers = _helpers(package, root, modules, sources)
    patch = PackagePatch(package)
    saved = {package.__name__ + "." + name: modules.get(path) for name, path in helpers.items()}
    for path, module in modules.items():
        if path in helpers.values():
            continue
        old, new = previous.get(path), sources[path]
        if path == entry:
            patch.prepare(module, _entry(previous[path], legacy=True), _entry(new))
        elif old is not None and old != new:
            patch.prepare(module, old, new)
        layout = patch.layouts.get(module) or Layout.parse(module, new)
        for name, ref in layout.imports.items():
            if ref.source in saved:
                patch.imports[module, name] = ref
    staged: dict[str, ModuleType] = {}
    targets = dict(modules)
    try:
        for name, path in helpers.items():
            targets[path] = staged[name] = _load(package, name, path, sources[path])
        _check_calls(staged, sources)
        _inventory(patch, staged["missing_media"])
        patch.apply({module: sources[path] for path, module in targets.items()})
        vars(package).update(staged)
        sources.update(patch.added_sources)
    except BaseException:
        for fullname, original in saved.items():
            if original is None:
                sys.modules.pop(fullname, None)
            else:
                sys.modules[fullname] = original
        raise
