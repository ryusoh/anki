"""Read-only search for local media absent after a successful media sync."""

from __future__ import annotations

import os
import re
import stat
from html import unescape
from pathlib import Path
from threading import Event
from typing import Any
from unicodedata import normalize
from urllib.parse import unquote

from .cleanup import is_media_name
from .references import remove_references

_BATCH = 2000
# A cheap first pass limits full HTML parsing to notes with possible missing files.
_CANDIDATE = re.compile(
    r"""\[sound:([^\[\]<>\x1f]+)\]|"""
    r"""\s(?:src|poster|data)\s*=\s*(?:"([^"<>\x1f]+)"|'([^'<>\x1f]+)'|([^\s<>]+))""",
    re.IGNORECASE,
)
_UNSAFE = re.compile(r"[\x00-\x1f\ufffd/\\:?#{}]")


def absent(folder: Path, name: str) -> bool:
    """Only an absent directory entry counts. Dangling links and I/O errors do not."""
    try:
        (folder / name).lstat()
    except FileNotFoundError:
        try:
            return stat.S_ISDIR(folder.lstat().st_mode)
        except OSError:
            return False
    except OSError:
        return False
    return False


def _missing_names(fields: str, folder: Path, present: set[str]) -> set[str]:
    missing = set()
    for match in _CANDIDATE.finditer(fields):
        raw = normalize("NFC", unescape(match[1] or match[2] or match[3] or match[4]))
        if raw.casefold() in present:
            continue
        # Sound tags use literal filenames. HTML URLs can encode special characters.
        decoded = normalize("NFC", unquote(raw))
        name = raw if match[1] else decoded
        if (
            decoded.casefold() in present
            or decoded != decoded.strip()
            or _UNSAFE.search(decoded)
            or not is_media_name(name)
        ):
            continue
        if absent(folder, name) and remove_references(fields, {name}) != fields:
            missing.add(name)
    return missing


def find_missing(col: Any, folder: Path, stop: Event, *, synced_at: int) -> dict[int, set[str]]:
    if stop.is_set():
        return {}
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise NotADirectoryError(folder)
    with os.scandir(folder) as entries:
        present = {normalize("NFC", entry.name).casefold() for entry in entries}
    missing = {}
    last = 0
    while not stop.is_set():
        rows = col.db.all(
            "select id, flds from notes where id > ? and mod < ? order by id limit ?",
            last,
            synced_at,
            _BATCH,
        )
        for nid, fields in rows:
            if stop.is_set():
                return {}
            if names := _missing_names(fields, folder, present):
                missing[nid] = names
        if len(rows) < _BATCH:
            return missing
        last = rows[-1][0]
    return {}
