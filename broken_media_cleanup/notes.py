"""Batch media reference edits into one undoable Anki note update."""

from __future__ import annotations

from collections import Counter
from threading import Event
from typing import Any
from unicodedata import normalize

from anki import errors  # type: ignore

from .cleanup import Scan, move_to_trash
from .duplicates import DuplicatePlan
from .empty_markup import field_has_content
from .missing_media import absent
from .references import redirect_references, remove_duplicate_references, remove_references
from .unused_media import Unused

# Encoded filenames can differ from every literal spelling on disk.
_ENCODED = (
    r"""(?i)(?:\[sound:|(?:src|poster|data)\s*=\s*["']?)"""
    r"""[^<>\x1f\]"']*(?:%[a-f0-9]{2}|&(?:#?[a-z0-9]+);)"""
)


def _candidate_ids(col: Any, files: Scan, stop: Event) -> set[int]:
    names = sorted(
        {normalize("NFC", name) for name in files.files}
        | {normalize("NFD", name) for name in files.files}
    )
    candidates: set[int] = set()
    for offset in range(0, len(names), 100):
        if stop.is_set():
            break
        batch = names[offset : offset + 100]
        terms = ["instr(flds, ?)"] * len(batch)
        if offset == 0:
            terms.append("flds regexp ?")
            batch.append(_ENCODED)
        candidates.update(col.db.list("select id from notes where " + " or ".join(terms), *batch))
    return candidates


def _should_tag_empty_note(note: Any, fields: list[str]) -> bool:
    return (
        not any(map(field_has_content, fields))
        and any(map(field_has_content, note.fields))
        and not any(tag.casefold() == "cf" for tag in note.tags)
    )


def clean_collection(
    col: Any,
    files: Scan,
    stop: Event,
    *,
    remove_refs: bool = True,
    tag_empty_notes: bool = True,
    missing: dict[int, set[str]] | None = None,
    repeated: set[int] | None = None,
    synced_at: int = 0,
    unused: Unused | None = None,
    damaged_ids: set[int] | None = None,
) -> Scan:
    # Read and parse before moving anything. Replan from the original fields if a
    # file was skipped or arrived between discovery and the collection operation.
    damaged = set(files.files)
    missing = missing or {}
    copies = DuplicatePlan()
    if (
        remove_refs
        and unused
        and unused.duplicate_plan.redirects
        and col.mod == unused.collection_mod
    ):
        copies = unused.duplicate_plan
    planned = []
    repeat_ids = repeated or set()
    if remove_refs:
        synced_ids = missing.keys() | copies.notes.keys() | repeat_ids
        if damaged_ids is None:
            damaged_ids = _candidate_ids(col, files, stop)
        for nid in sorted(damaged_ids | synced_ids):
            if stop.is_set():
                break
            try:
                note = col.get_note(nid)
            except errors.NotFoundError:
                # A note can be deleted between discovery and this collection operation.
                if nid in synced_ids:
                    continue
                raise
            candidates = missing[nid] if nid in missing and note.mod < synced_at else set()
            lost = {
                name
                for name in candidates - damaged
                if any(remove_references(field, {name}) != field for field in note.fields)
            }
            names = damaged | lost
            fields = [remove_references(field, names) for field in note.fields]
            if fields != note.fields or nid in copies.notes or nid in repeat_ids:
                planned.append((nid, note, fields, lost))

    result = move_to_trash(files, col.media.trash_files, stop)
    redirects = {}
    if unused is not None and not stop.is_set():
        for name in damaged:
            unused.files.pop(name, None)
        if col.mod == unused.collection_mod:
            trashed = move_to_trash(unused, col.media.trash_files, stop)
            result.unused = set(trashed.files)
            result.skipped += trashed.skipped
            redirects = copies.verified(files.folder, damaged | unused.files.keys())
    moved = set(result.files)
    cancelled = stop.is_set()
    if not planned or (cancelled and not moved):
        return result
    # A second Sync can cancel the scan after a confirmed move. Finish the
    # matching reference edits before the queued Sync gets the collection.
    if cancelled:
        redirects = {}
        repeated = None
    changed = []
    removed = set()
    saved = {}
    repeats = 0
    tagged = 0
    redirected: Counter[str] = Counter()
    for nid, note, fields, lost in planned:
        still_missing = (
            set() if cancelled else {name for name in lost if absent(files.folder, name)}
        )
        if moved != damaged or lost != still_missing:
            fields = [remove_references(field, moved | still_missing) for field in note.fields]
        if redirects and nid in copies.notes:
            targets = {name: redirects[name] for name in copies.notes[nid] if name in redirects}
            if targets and note.mod < synced_at:
                for idx, text in enumerate(fields):
                    fields[idx], counts = redirect_references(text, targets)
                    redirected.update(counts)
                saved[nid] = fields
        # Redirecting two filenames to one can create repeats in the same update.
        if repeated is not None and (nid in repeat_ids or nid in saved) and note.mod < synced_at:
            for idx, text in enumerate(fields):
                fields[idx], count = remove_duplicate_references(text, files.folder)
                repeats += count
        if fields != note.fields:
            if tag_empty_notes and _should_tag_empty_note(note, fields):
                note.tags.append("cf")
                tagged += 1
            note.fields[:] = fields
            removed.update(still_missing)
            changed.append(note)
    if changed and (moved or not stop.is_set()):
        result.changes = col.update_notes(changed)
        result.notes = len(changed)
        result.tagged = tagged
        result.repeated = repeats
        result.missing = removed
        if redirects:
            expected: Counter[str] = Counter()
            for counts in copies.notes.values():
                expected.update(counts)
            complete = {
                name: keep for name, keep in redirects.items() if redirected[name] == expected[name]
            }
            copies.trash_saved(col, result, stop, complete, saved)
    return result
