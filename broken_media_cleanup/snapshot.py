"""A private, read-only view of a stable collection revision for media scans."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from typing import Any


class SnapshotChanged(Exception):
    """The source changed or the scan was cancelled before it could use this copy."""


def _state(source: Path) -> dict[Path, tuple[int, ...]]:
    files: dict[Path, tuple[int, ...]] = {}
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = Path(str(source) + suffix)
        try:
            info = path.stat()
        except FileNotFoundError:
            if not suffix:
                raise SnapshotChanged from None
            continue
        if suffix == "-journal":
            if info.st_size:
                raise SnapshotChanged
            continue
        files[path] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return files


def _copy(paths: list[Path], directory: Path) -> None:
    if os.name != "posix":
        for path in paths:
            shutil.copyfile(path, directory / path.name)
        return
    # Closing any descriptor to the live database releases this process's POSIX
    # locks on it. Only the child opens the source, including the WAL sidecars.
    if sys.platform == "darwin" and paths[0].stat().st_dev == directory.stat().st_dev:
        clone = subprocess.run(["/bin/cp", "-c", *paths, directory], stderr=subprocess.DEVNULL)
        if not clone.returncode:
            return
    subprocess.run(["/bin/cp", *paths, directory], check=True, stderr=subprocess.DEVNULL)


def _compare(left: str, right: str) -> int:
    left, right = left.casefold(), right.casefold()
    return (left > right) - (left < right)


@contextmanager
def database_copy(path: str, stop: Event) -> Iterator[Path]:
    if stop.is_set():
        raise SnapshotChanged
    source = Path(path).absolute()
    with TemporaryDirectory() as tmp:
        before = _state(source)
        try:
            _copy(list(before), Path(tmp))
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            if before != _state(source):
                raise SnapshotChanged from exc
            raise OSError("Could not copy the database for media cleanup") from exc
        if stop.is_set() or before != _state(source):
            raise SnapshotChanged

        yield Path(tmp) / source.name


@contextmanager
def snapshot(path: str, mod: int, models: list[dict], stop: Event) -> Iterator[SimpleNamespace]:
    """Pair a stable on-disk revision with the caller's detached note types."""
    with (
        database_copy(path, stop) as copied,
        closing(sqlite3.connect(copied.as_uri() + "?mode=ro", uri=True)) as db,
    ):
        db.set_progress_handler(stop.is_set, 10000)
        db.create_collation("unicase", _compare)
        db.create_function("regexp", 2, lambda pattern, text: bool(re.search(pattern, text)))
        if db.execute("select mod from col").fetchall() != [(mod,)]:
            raise SnapshotChanged

        def rows(sql: str, *args: Any) -> list[tuple]:
            if stop.is_set():
                raise SnapshotChanged
            try:
                return db.execute(sql, args).fetchall()
            except sqlite3.OperationalError as exc:
                if stop.is_set():
                    raise SnapshotChanged from exc
                raise

        yield SimpleNamespace(
            mod=mod,
            models=SimpleNamespace(all=lambda: models),
            db=SimpleNamespace(all=rows, list=lambda sql, *args: [r[0] for r in rows(sql, *args)]),
        )
