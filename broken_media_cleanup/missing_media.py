"""Read-only search for missing and repeated media references after sync."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from threading import Event
from typing import Any
from unicodedata import normalize
from urllib.parse import unquote

from .cleanup import is_media_name
from .references import remove_references

_BATCH = 2000
# A cheap first pass limits HTML parsing to potential missing or repeated references.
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


@dataclass
class ReferenceScan:
    missing: dict[int, set[str]] = field(default_factory=dict)
    # An empty set still enables cleanup of repeats created by filename redirects.
    repeated: set[int] | None = None


def _scan_field(
    text: str, folder: Path, present: set[str], check_missing: bool, check_repeated: bool
) -> tuple[set[str], bool, bool]:
    missing = set()
    seen: set[str] = set()
    repeated = False
    checked_disk = False
    for match in _CANDIDATE.finditer(text):
        raw = normalize("NFC", unescape(match[1] or match[2] or match[3] or match[4]))
        # Sound tags use literal filenames. HTML URLs can encode special characters.
        decoded = normalize("NFC", unquote(raw))
        name = raw if match[1] else decoded
        if check_repeated and name.casefold() in present:
            repeated |= name in seen
            seen.add(name)
        if (
            not check_missing
            or raw.casefold() in present
            or decoded.casefold() in present
            or decoded != decoded.strip()
            or _UNSAFE.search(decoded)
            or not is_media_name(name)
        ):
            continue
        # A failed lookup or a file racing the directory scan must be retried.
        checked_disk = True
        if absent(folder, name) and remove_references(text, {name}) != text:
            missing.add(name)
    return missing, repeated, checked_disk


def _scan_note(
    result: ReferenceScan,
    nid: int,
    fields: str,
    folder: Path,
    present: set[str],
    check_missing: bool,
) -> bool:
    """Only cache negatives determined entirely by the text and the directory listing."""
    clean = True
    for text in fields.split("\x1f"):
        if not text:
            continue
        names, repeated, checked_disk = _scan_field(
            text, folder, present, check_missing, result.repeated is not None
        )
        if names:
            result.missing.setdefault(nid, set()).update(names)
        if repeated and result.repeated is not None:
            result.repeated.add(nid)
        if checked_disk or repeated:
            clean = False
    return clean


def _inventory_key(present: set[str], check_missing: bool, check_repeated: bool) -> bytes:
    from hashlib import sha256

    digest = sha256(bytes((check_missing, check_repeated)))
    for name in sorted(present):
        digest.update(os.fsencode(name))
        digest.update(b"\x00")
    return digest.digest()


def find_references(
    col: Any,
    folder: Path,
    stop: Event,
    *,
    synced_at: int,
    check_missing: bool = True,
    check_repeated: bool = False,
    cache: dict[bytes, set[bytes]] | None = None,
) -> ReferenceScan:
    from hashlib import sha256

    if stop.is_set():
        return ReferenceScan()
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise NotADirectoryError(folder)
    with os.scandir(folder) as entries:
        present = {normalize("NFC", entry.name).casefold() for entry in entries}
    result = ReferenceScan(repeated=set() if check_repeated else None)
    if not check_missing and not present:
        return result
    key = _inventory_key(present, check_missing, check_repeated) if cache is not None else b""
    previous = cache.get(key, set()) if cache is not None else set()
    clean: set[bytes] = set()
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
                return ReferenceScan()
            # mod has second granularity. Hash the complete row, including field boundaries.
            digest = sha256(fields.encode()).digest() if cache is not None else None
            if digest in previous or _scan_note(
                result, nid, fields, folder, present, check_missing
            ):
                if digest is not None:
                    clean.add(digest)
        if len(rows) < _BATCH:
            if stop.is_set():
                return ReferenceScan()
            if cache is not None:
                cache.clear()
                cache[key] = clean
            return result
        last = rows[-1][0]
    return ReferenceScan()
