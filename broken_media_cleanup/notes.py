"""Batch Anki note edits for the files moved in one cleanup."""

from __future__ import annotations

from threading import Event
from typing import Any
from unicodedata import normalize

from .cleanup import Scan, move_to_trash
from .references import remove_references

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


def clean_collection(col: Any, files: Scan, stop: Event, *, remove_refs: bool = True) -> Scan:
    # Read and parse before moving anything. If a file is skipped, replan against
    # only the confirmed moves using the original note fields.
    names = set(files.files)
    planned = []
    if remove_refs:
        for nid in sorted(_candidate_ids(col, files, stop)):
            if stop.is_set():
                break
            note = col.get_note(nid)
            fields = [remove_references(field, names) for field in note.fields]
            if fields != note.fields:
                planned.append((note, fields))

    result = move_to_trash(files, col.media.trash_files, stop)
    if not planned or not result.files or stop.is_set():
        return result

    moved = set(result.files)
    changed = []
    for note, fields in planned:
        if moved != names:
            fields = [remove_references(field, moved) for field in note.fields]
        if fields != note.fields:
            note.fields[:] = fields
            changed.append(note)
    if changed and not stop.is_set():
        result.changes = col.update_notes(changed)
        result.notes = len(changed)
    return result
