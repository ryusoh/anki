"""Use the synced media index as a hint and verify candidate contents on disk."""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Any
from unicodedata import normalize

from .cleanup import Scan, _inspect, _safe_destination, _unchanged, move_to_trash
from .references import redirect_references

_UNSAFE = re.compile(r"[\x00-\x1f<>\[\]/\\:?#{}%]")


@dataclass
class DuplicatePlan:
    redirects: dict[str, str] = field(default_factory=dict)
    states: dict[str, os.stat_result] = field(default_factory=dict)
    notes: dict[int, Counter[str]] = field(default_factory=dict)

    def verified(self, folder: Path, excluded: set[str]) -> dict[str, str]:
        verified = {}
        for source, keep in self.redirects.items():
            if source in excluded or keep in excluded:
                continue
            try:
                if (
                    _safe_destination(folder, source)
                    and _unchanged(self.states[source], (folder / source).lstat())
                    and _unchanged(self.states[keep], (folder / keep).lstat())
                ):
                    verified[source] = keep
            except OSError:
                continue
        return verified

    def trash_saved(
        self,
        col: Any,
        result: Scan,
        stop: Event,
        redirects: dict[str, str],
        saved: dict[int, list[str]],
    ) -> None:
        # Verify the persisted fields before retiring any of the old filenames.
        for nid, fields in saved.items():
            if stop.is_set() or col.get_note(nid).fields != fields:
                result.skipped += len(redirects)
                return
        for source, keep in redirects.items():
            if stop.is_set():
                return
            try:
                if not _unchanged(self.states[keep], (result.folder / keep).lstat()):
                    result.skipped += 1
                    continue
            except OSError:
                result.skipped += 1
                continue
            copy = Scan(result.folder, result.cutoff, {source: (self.states[source], "重複")})
            moved = move_to_trash(copy, col.media.trash_files, stop)
            if source in moved.files:
                result.duplicates[source] = keep
            result.skipped += moved.skipped


def _indexed_groups(folder: Path) -> list[list[str]]:
    # Anki 25.02 stores the synchronized media checksums beside collection.media.
    # An unavailable or incompatible index defers deduplication until a later sync.
    path = folder.with_name(folder.name + ".db2")
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return []
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
            rows = db.execute(
                "select fname, csum from media where csum in "
                "(select csum from media where csum is not null group by csum having count(*)>1)"
            )
            for name, checksum in rows:
                if name == name.strip() and not _UNSAFE.search(name):
                    groups[checksum, Path(name).suffix.lower()].append(normalize("NFC", name))
    except (OSError, sqlite3.Error):
        return []
    return [names for names in groups.values() if len(names) > 1]


def _same_bytes(first: Path, second: Path, stop: Event) -> bool:
    with first.open("rb") as left, second.open("rb") as right:
        while not stop.is_set():
            block = left.read(65536)
            if block != right.read(65536):
                return False
            if not block:
                return True
    return False


class DuplicateFinder:
    def __init__(self, folder: Path, eligible: set[str], dynamic: set[str]) -> None:
        self.folder = folder
        self.groups = _indexed_groups(folder)
        self.names = {
            name.casefold(): name
            for group in self.groups
            for name in group
            if name.casefold() in eligible and Path(name).suffix.lower() not in dynamic
        }
        self.blocked: set[str] = set()
        self.counts: Counter[str] = Counter()
        self.notes: dict[int, Counter[str]] = {}

    def observe(
        self, nid: int, fields: str, matches: set[str], protect: Callable[[str], set[str]]
    ) -> None:
        # Removing only the recognized filename spans exposes literal mentions,
        # CSS, and other references the note editor cannot safely redirect.
        mask = {self.names[key]: "" for key in matches}
        counts: Counter[str] = Counter()
        for field_text in fields.split("\x1f"):
            masked, found = redirect_references(field_text, mask)
            counts.update(found)
            self.blocked.update(protect(masked))
        if counts:
            self.notes[nid] = counts
            self.counts.update(counts)

    def finish(self, cutoff: float, stop: Event) -> DuplicatePlan:
        plan = DuplicatePlan()
        for group in self.groups:
            if stop.is_set():
                return DuplicatePlan()
            states = {}
            for name in group:
                if not self.counts[name] or name.casefold() in self.blocked:
                    continue
                path = self.folder / name
                try:
                    info = path.lstat()
                    if (
                        stat.S_ISREG(info.st_mode)
                        and info.st_nlink == 1
                        and info.st_size
                        and max(info.st_mtime, info.st_ctime) <= cutoff
                        and not _inspect(path, info.st_size, stop)
                    ):
                        states[name] = info
                except OSError:
                    continue
            if len(states) < 2:
                continue
            keep = min(states, key=lambda n: (-self.counts[n], len(n), n))
            for name, info in states.items():
                if name == keep or info.st_size != states[keep].st_size:
                    continue
                try:
                    if _same_bytes(self.folder / keep, self.folder / name, stop):
                        plan.redirects[name] = keep
                        plan.states[name] = info
                        plan.states[keep] = states[keep]
                except OSError:
                    continue
        plan.notes = {
            nid: counts
            for nid, counts in self.notes.items()
            if counts.keys() & plan.redirects.keys()
        }
        return plan
