"""Check that live callers can still use the same positional and keyword arguments."""

from __future__ import annotations

import ast
from types import FunctionType
from typing import Any

from .state import RestartRequired


def _names(args: list[ast.arg]) -> list[str]:
    return [arg.arg for arg in args]


def _capture(arg: ast.arg | None) -> str | None:
    return arg.arg if arg else None


def check_signature(old: ast.arguments, new: ast.arguments, live: FunctionType) -> None:
    # Keep the existing prefix, including its positional-only boundary.
    if (
        _names(old.posonlyargs) != _names(new.posonlyargs)
        or _names(old.args) != _names(new.args[: len(old.args)])
        or _names(old.kwonlyargs) != _names(new.kwonlyargs[: len(old.kwonlyargs)])
        or _capture(old.vararg) != _capture(new.vararg)
        or _capture(old.kwarg) != _capture(new.kwarg)
    ):
        raise RestartRequired
    added = len(new.args) - len(old.args)
    if added and (old.vararg or old.kwarg):
        raise RestartRequired
    if old.kwarg and len(new.kwonlyargs) != len(old.kwonlyargs):
        raise RestartRequired
    if len(new.defaults) < len(old.defaults) + added:
        raise RestartRequired
    for index, expr in enumerate(new.kw_defaults):
        if expr is None and (index >= len(old.kw_defaults) or old.kw_defaults[index] is not None):
            raise RestartRequired
    # Keep runtime overrides that changed the call contract out of the migration.
    if len(live.__defaults__ or ()) != len(old.defaults) or set(live.__kwdefaults__ or ()) != {
        arg.arg for arg, default in zip(old.kwonlyargs, old.kw_defaults) if default is not None
    }:
        raise RestartRequired


def default_expressions(args: ast.arguments) -> dict[str, ast.expr]:
    positional = args.posonlyargs + args.args
    values = {
        arg.arg: expr
        for arg, expr in zip(positional[len(positional) - len(args.defaults) :], args.defaults)
    }
    values.update(
        (arg.arg, expr) for arg, expr in zip(args.kwonlyargs, args.kw_defaults) if expr is not None
    )
    return values


def live_defaults(function: FunctionType) -> dict[str, Any]:
    code = function.__code__
    values = function.__defaults__ or ()
    names = code.co_varnames[code.co_argcount - len(values) : code.co_argcount]
    return {**dict(zip(names, values)), **(function.__kwdefaults__ or {})}
