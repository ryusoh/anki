"""Read-only media scan and a separate, revalidated Anki trash operation."""

from __future__ import annotations

import os
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any

from .damage import damage

_EXTENSIONS = frozenset(
    ".jpg .jpeg .png .gif .webp .bmp .tif .tiff .svg .avif .heic .ico .apng "
    ".mp3 .m4a .aac .flac .ogg .oga .opus .wav .weba .aiff .aif .wma "
    ".mp4 .m4v .mov .webm .mkv .avi .ogv .mpeg .mpg .wmv .3gp".split()
)
_GRACE_SECONDS = 600
_MESSAGE_LIMIT = 2048


@dataclass
class Scan:
    folder: Path
    cutoff: float
    files: dict[str, tuple[os.stat_result, str]] = field(default_factory=dict)
    skipped: int = 0
    missing: set[str] = field(default_factory=set)
    unused: set[str] = field(default_factory=set)
    duplicates: dict[str, str] = field(default_factory=dict)
    repeated: int = 0
    notes: int = 0
    tagged: int = 0
    changes: Any = None


def is_media_name(name: str) -> bool:
    return not name.startswith((".", "_")) and os.path.splitext(name)[1].lower() in _EXTENSIONS


def _inspect(path: Path, size: int, stop: Event) -> str | None:
    with path.open("rb", buffering=0) as stream:
        if size <= _MESSAGE_LIMIT:
            data = stream.read(size + 1)
            return damage(data) if len(data) == size else None

        # Only a complete run of zeros qualifies in a large file.
        remaining = size
        chunk = 64
        while remaining and not stop.is_set():
            block = stream.read(min(remaining, chunk))
            if not block or block.strip(b"\x00"):
                return None
            remaining -= len(block)
            chunk = 65536
        return "全バイトがゼロ" if not remaining else None


def scan(folder: Path, stop: Event, *, since: float = 0, cutoff: float | None = None) -> Scan:
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise NotADirectoryError(folder)
    result = Scan(folder, time.time() - _GRACE_SECONDS if cutoff is None else cutoff)
    with os.scandir(folder) as entries:
        for entry in entries:
            if stop.is_set():
                break
            if not is_media_name(entry.name):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    continue
                if not since <= max(info.st_mtime, info.st_ctime) <= result.cutoff:
                    continue
                reason = _inspect(Path(entry.path), info.st_size, stop)
                if reason:
                    result.files[entry.name] = (info, reason)
            except OSError:
                result.skipped += 1
    return result


def _unchanged(before: os.stat_result, after: os.stat_result) -> bool:
    return (
        os.path.samestat(before, after)
        and before.st_mode == after.st_mode
        and before.st_nlink == after.st_nlink
        and before.st_size == after.st_size
        and before.st_mtime_ns == after.st_mtime_ns
        and before.st_ctime_ns == after.st_ctime_ns
    )


def _safe_destination(folder: Path, name: str) -> bool:
    # Anki 25.02.5 replaces any same-named file already in media.trash.
    trash = folder.with_name("media.trash")
    try:
        if not stat.S_ISDIR(trash.lstat().st_mode):
            return False
        (trash / name).lstat()
    except FileNotFoundError:
        return True
    return False


def move_to_trash(scan: Scan, trash_files: Callable[[list[str]], None], stop: Event) -> Scan:
    result = Scan(scan.folder, scan.cutoff, skipped=scan.skipped)
    for name, (before, reason) in scan.files.items():
        if stop.is_set():
            break
        try:
            if (
                not stat.S_ISDIR(scan.folder.lstat().st_mode)
                or not _safe_destination(scan.folder, name)
                or not _unchanged(before, (scan.folder / name).lstat())
            ):
                result.skipped += 1
                continue
            trash_files([name])
            # The backend can return success when the source disappeared before rename.
            moved = scan.folder.with_name("media.trash") / name
            if not os.path.samestat(before, moved.lstat()) or os.path.lexists(scan.folder / name):
                result.skipped += 1
                continue
            result.files[name] = (before, reason)
        except OSError:
            result.skipped += 1
    return result
