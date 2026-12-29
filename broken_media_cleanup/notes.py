"""Batch Anki note edits for trashed and missing media in one cleanup."""

from __future__ import annotations

from threading import Event
from typing import Any
from unicodedata import normalize

from anki import errors  # type: ignore

from .cleanup import Scan, move_to_trash
from .missing_media import absent
from .references import remove_references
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


def clean_collection(
    col: Any,
    files: Scan,
    stop: Event,
    *,
    remove_refs: bool = True,
    missing: dict[int, set[str]] | None = None,
    synced_at: int = 0,
    unused: Unused | None = None,
) -> Scan:
    # Read and parse before moving anything. Replan from the original fields if a
    # file was skipped or arrived between discovery and the collection operation.
    damaged = set(files.files)
    missing = missing or {}
    planned = []
    if remove_refs:
        for nid in sorted(_candidate_ids(col, files, stop) | missing.keys()):
            if stop.is_set():
                break
            try:
                note = col.get_note(nid)
            except errors.NotFoundError:
                # A note can be deleted between discovery and this collection operation.
                if nid in missing:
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
            if fields != note.fields:
                planned.append((note, fields, lost))

    result = move_to_trash(files, col.media.trash_files, stop)
    if unused is not None and not stop.is_set():
        for name in damaged:
            unused.files.pop(name, None)
        if col.mod == unused.collection_mod:
            trashed = move_to_trash(unused, col.media.trash_files, stop)
            result.unused = set(trashed.files)
            result.skipped += trashed.skipped
    if not planned or stop.is_set():
        return result

    moved = set(result.files)
    changed = []
    removed = set()
    for note, fields, lost in planned:
        still_missing = {name for name in lost if absent(files.folder, name)}
        if moved != damaged or lost != still_missing:
            fields = [remove_references(field, moved | still_missing) for field in note.fields]
        if fields != note.fields:
            note.fields[:] = fields
            removed.update(still_missing)
            changed.append(note)
    if changed and not stop.is_set():
        result.changes = col.update_notes(changed)
        result.notes = len(changed)
        result.missing = removed
    return result
