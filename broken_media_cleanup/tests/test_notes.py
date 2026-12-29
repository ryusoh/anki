from __future__ import annotations

import re
import sqlite3
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from broken_media_cleanup.cleanup import scan
from broken_media_cleanup.notes import clean_collection


@pytest.fixture
def collection(tmp_path):
    db = sqlite3.connect(":memory:")
    db.create_function("regexp", 2, lambda pattern, text: bool(re.search(pattern, text)))
    db.execute("create table notes(id integer primary key, flds text)")
    folder = tmp_path / "collection.media"
    trash = tmp_path / "media.trash"
    folder.mkdir()
    trash.mkdir()

    def move(names):
        for name in names:
            (folder / name).rename(trash / name)

    def read(nid):
        fields = db.execute("select flds from notes where id = ?", (nid,)).fetchone()[0]
        return SimpleNamespace(id=nid, fields=fields.split("\x1f"))

    col = Mock()
    col.db.list.side_effect = lambda sql, *args: [row[0] for row in db.execute(sql, args)]
    col.get_note.side_effect = read
    col.media.trash_files.side_effect = move
    yield col, folder, db
    db.close()


def run(col, folder, **kwargs):
    stop = Event()
    return clean_collection(col, scan(folder, stop, cutoff=time.time() + 5), stop, **kwargs)


def test_save_once_for_all_fields_of_only_confirmed_files(collection):
    col, folder, db = collection
    for name in ("a'b.jpg", "声 1.mp3", "bad.mp3", "collision.wav"):
        (folder / name).touch()
    (folder.parent / "media.trash" / "collision.wav").touch()
    db.executemany(
        "insert into notes values(?, ?)",
        [
            (1, """one\x1f<img src="a&#39;b.jpg">[sound:bad.mp3]"""),
            (2, "two [sound:声 1.mp3]\x1f[sound:bad.mp3][sound:missing.wav][sound:collision.wav]"),
            (3, 'three\x1f<audio src="%E5%A3%B0%201.mp3"></audio>'),
            (4, "bad.mp3\x1f[sound:other.mp3]"),
            (5, "five\x1f[sound:collision.wav]"),
        ],
    )
    report = run(col, folder)
    assert report.notes == 3
    assert report.changes is col.update_notes.return_value
    assert report.skipped == 1
    col.update_notes.assert_called_once()
    (saved,) = col.update_notes.call_args.args
    assert {note.id: note.fields for note in saved} == {
        1: ["one", ""],
        2: ["two ", "[sound:missing.wav][sound:collision.wav]"],
        3: ["three", ""],
    }


@pytest.mark.parametrize("case", ["error", "noop", "replaced", "disabled"])
def test_no_note_changes_without_confirmed_removal(collection, case):
    col, folder, db = collection
    (folder / "bad.mp3").touch()
    db.execute("insert into notes values(1,'word\x1f[sound:bad.mp3]')")
    if case == "error":
        col.media.trash_files.side_effect = PermissionError
    elif case == "noop":
        col.media.trash_files.side_effect = None
    elif case == "replaced":
        move = col.media.trash_files.side_effect

        def replace(names):
            move(names)
            (folder / "bad.mp3").write_bytes(b"repaired")

        col.media.trash_files.side_effect = replace
    report = run(col, folder, remove_refs=case != "disabled")
    assert report.notes == 0
    col.update_notes.assert_not_called()
    if case == "disabled":
        col.db.list.assert_not_called()
        assert not (folder / "bad.mp3").exists()


def test_cancel_during_note_lookup_preserves_files_and_references(collection):
    col, folder, db = collection
    (folder / "bad.mp3").touch()
    stop = Event()
    col.db.list.side_effect = lambda *_: stop.set() or [1]
    result = clean_collection(col, scan(folder, stop, cutoff=time.time() + 5), stop)
    assert not result.files
    col.media.trash_files.assert_not_called()
    col.update_notes.assert_not_called()


def test_failed_note_read_leaves_media_available_for_retry(collection):
    col, folder, db = collection
    (folder / "bad.mp3").touch()
    db.execute("insert into notes values(1,'word\x1f[sound:bad.mp3]')")
    col.get_note.side_effect = RuntimeError("collection unavailable")
    with pytest.raises(RuntimeError):
        run(col, folder)
    col.media.trash_files.assert_not_called()
    assert (folder / "bad.mp3").exists()
