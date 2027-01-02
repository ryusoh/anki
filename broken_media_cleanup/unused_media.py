"""Read-only inventory of ordinary files no longer mentioned by the collection."""

from __future__ import annotations

import os
import re
import stat
from collections import defaultdict
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from threading import Event
from typing import Any
from unicodedata import normalize
from urllib.parse import unquote

from .cleanup import Scan, is_media_name
from .duplicates import DuplicateFinder, DuplicatePlan

_GRACE = 24 * 60 * 60
_BATCH = 2000
_EXTENSION = re.compile(r"\.[a-z0-9]{3}")
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|(\r\n|[\r\n\f])|(.))")
_DYNAMIC = re.compile(r"""}}[^<>\s{}"'/]*(\.[a-z0-9]{3,4})\b""", re.IGNORECASE)


@dataclass
class Unused(Scan):
    collection_mod: int = 0
    duplicate_plan: DuplicatePlan = field(default_factory=DuplicatePlan)


def _key(value: str) -> str:
    return normalize("NFC", value).casefold()


def _css_char(match: re.Match[str]) -> str:
    if match[1]:
        code = int(match[1], 16)
        if not code or code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
            return "\ufffd"
        return chr(code)
    # Escaped line breaks continue a CSS string without inserting a character.
    return match[3] or ""


class _Candidates:
    """Match literal filenames anywhere, including plain fields used in templates."""

    def __init__(self, names: list[str]) -> None:
        self.remaining = {_key(name) for name in names}
        self.dynamic_extensions: set[str] = set()
        self.tracked: set[str] = set()
        # Index by the end of the stem so a space or punctuation inside a name
        # needs no special parsing. A partial match only retains an extra file.
        self.lengths: dict[str, set[tuple[int, int]]] = defaultdict(set)
        self.widths: set[int] = set()
        for name in self.remaining:
            stem, extension = os.path.splitext(name)
            suffix = stem[-4:]
            self.widths.add(len(suffix))
            self.lengths[suffix].add((len(stem), len(extension)))

    def protect(self, text: str) -> set[str]:
        self.matches: set[str] = set()
        if "." not in text and "%" not in text and "&" not in text and "\\" not in text:
            return self.matches
        self._protect_urls(text)
        html = unescape(text)
        if html != text:
            self._protect_urls(html)
        return self.matches

    def _protect_urls(self, text: str) -> None:
        self._match(text)
        if "%" in text:
            self._match(unquote(text))
        if "\\" in text:
            css = _CSS_ESCAPE.sub(_css_char, text)
            self._match(css)
            if "%" in css:
                self._match(unquote(css))

    def protect_template(self, text: str) -> None:
        self.protect(text)
        # A template such as [sound:{{Word}}.mp3] assembles the name at render time.
        self.dynamic_extensions.update(_DYNAMIC.findall(text.casefold()))

    def _match(self, text: str) -> None:
        text = _key(text)
        for match in _EXTENSION.finditer(text):
            dot = match.start()
            for width in self.widths:
                suffix = text[max(0, dot - width) : dot]
                for before, after in self.lengths.get(suffix, ()):
                    key = text[max(0, dot - before) : dot + after]
                    self.remaining.discard(key)
                    if key in self.tracked:
                        self.matches.add(key)


def _protect_templates(col: Any, candidates: _Candidates) -> None:
    for model in col.models.all():
        candidates.protect_template(model["css"])
        for template in model["tmpls"]:
            for key in ("qfmt", "afmt", "bqfmt", "bafmt"):
                candidates.protect_template(template.get(key) or "")


def _protect_references(
    col: Any, candidates: _Candidates, stop: Event, finder: DuplicateFinder | None
) -> None:
    first = -(2**63)
    while (candidates.remaining or candidates.tracked) and not stop.is_set():
        rows = col.db.all(
            "select id, flds from notes where id >= ? order by id limit ?", first, _BATCH
        )
        for nid, fields in rows:
            if stop.is_set():
                return
            matches = candidates.protect(fields)
            if matches and finder:
                finder.observe(nid, fields, matches, candidates.protect)
        if len(rows) < _BATCH or rows[-1][0] == 2**63 - 1:
            return
        first = rows[-1][0] + 1


def _duplicate_finder(folder: Path, candidates: _Candidates, stop: Event) -> DuplicateFinder | None:
    from .snapshot import SnapshotChanged, database_copy

    index = folder.with_name(folder.name + ".db2")
    try:
        if not stat.S_ISREG(index.lstat().st_mode):
            return None
        # The constructor reads the index. Byte comparisons need the original files.
        with database_copy(str(index), stop) as copied:
            finder = DuplicateFinder(
                copied.with_suffix(""), candidates.remaining, candidates.dynamic_extensions
            )
        finder.folder = folder
        return finder
    except (OSError, SnapshotChanged):
        return None


def find_unused(
    col: Any, folder: Path, stop: Event, *, synced_at: int, deduplicate: bool = False
) -> Unused:
    result = Unused(folder, synced_at - _GRACE)
    if stop.is_set() or not stat.S_ISDIR(folder.lstat().st_mode):
        return result
    names = []
    styles = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if stop.is_set():
                return result
            if entry.name.lower().endswith(".css"):
                styles.append(Path(entry.path))
            elif is_media_name(entry.name) and not entry.name.lower().startswith("latex-"):
                names.append(entry.name)
    if not names:
        return result
    result.collection_mod = col.mod
    candidates = _Candidates(names)
    for path in styles:
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                return result
            candidates.protect(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            return result
    _protect_templates(col, candidates)
    finder = _duplicate_finder(folder, candidates, stop) if deduplicate else None
    if finder:
        candidates.tracked = set(finder.names)
    _protect_references(col, candidates, stop, finder)
    if finder and not stop.is_set():
        result.duplicate_plan = finder.finish(result.cutoff, stop)
    for name in names:
        if stop.is_set():
            return Unused(folder, result.cutoff)
        if (
            _key(name) not in candidates.remaining
            or os.path.splitext(name)[1].lower() in candidates.dynamic_extensions
        ):
            continue
        try:
            info = (folder / name).lstat()
        except OSError:
            result.skipped += 1
            continue
        if (
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and max(info.st_mtime, info.st_ctime) <= result.cutoff
        ):
            result.files[name] = (info, "未使用")
    return result
