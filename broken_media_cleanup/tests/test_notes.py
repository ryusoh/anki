from __future__ import annotations

import re
import sqlite3
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from anki.errors import NotFoundError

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
        return SimpleNamespace(id=nid, fields=fields.split("\x1f"), mod=0)

    col = Mock()
    col.db.list.side_effect = lambda sql, *args: [row[0] for row in db.execute(sql, args)]
    col.get_note.side_effect = read
    col.media.trash_files.side_effect = move
    yield col, folder, db
    db.close()


def run(col, folder, **kwargs):
    stop = Event()
    return clean_collection(
        col, scan(folder, stop, cutoff=time.time() + 5), stop, synced_at=1, **kwargs
    )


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


def test_missing_only_cleanup_handles_all_fields_in_one_undo_step(collection):
    col, folder, db = collection
    db.executemany(
        "insert into notes values(?, ?)",
        [
            (1, '語\x1f<div>例</div>[sound:gone.mp3][sound:gone.mp3]'),
            (2, 'other\x1f<img src="gone%20photo.png">[sound:ok.mp3]'),
            (3, 'plain\x1f[sound:new.mp3]'),
        ],
    )
    report = run(col, folder, missing={1: {"gone.mp3"}, 2: {"gone photo.png"}, 3: {"old.mp3"}})
    col.media.trash_files.assert_not_called()
    col.update_notes.assert_called_once()
    assert report.notes == 2
    assert report.missing == {"gone.mp3", "gone photo.png"}
    (saved,) = col.update_notes.call_args.args
    assert {note.id: note.fields for note in saved} == {
        1: ["語", "<div>例</div>"],
        2: ["other", "[sound:ok.mp3]"],
    }


def test_deleted_note_does_not_block_other_missing_references(collection):
    col, folder, db = collection
    db.execute("insert into notes values(2,'term\x1f[sound:missing.mp3]')")
    remaining = col.get_note(2)
    col.get_note.side_effect = [NotFoundError("note deleted"), remaining]

    report = run(col, folder, missing={1: {"deleted.wav"}, 2: {"missing.mp3"}})

    assert report.notes == 1
    assert report.missing == {"missing.mp3"}
    assert remaining.fields == ["term", ""]
    col.update_notes.assert_called_once_with([remaining])


def test_recheck_each_missing_name_after_trash_and_before_save(collection):
    col, folder, db = collection
    (folder / "broken.jpg").touch()
    db.execute(
        "insert into notes values(1,?)",
        ('term\x1f<img src="broken.jpg">[sound:arriving.mp3][sound:gone.mp3]',),
    )
    move = col.media.trash_files.side_effect

    def finish_download(names):
        move(names)
        (folder / "arriving.mp3").write_bytes(b"audio")

    col.media.trash_files.side_effect = finish_download
    report = run(col, folder, missing={1: {"arriving.mp3", "gone.mp3"}})
    assert set(report.files) == {"broken.jpg"}
    assert report.missing == {"gone.mp3"}
    col.update_notes.assert_called_once()
    assert col.update_notes.call_args.args[0][0].fields == ["term", "[sound:arriving.mp3]"]


def test_newly_present_file_no_longer_changes_note(collection):
    col, folder, db = collection
    db.execute("insert into notes values(1,'term\x1f[sound:returning.wav]')")
    (folder / "returning.wav").write_bytes(b"restored audio")
    report = run(col, folder, missing={1: {"returning.wav"}})
    assert not report.missing
    col.update_notes.assert_not_called()


def test_disabling_references_applies_to_already_missing_files(collection):
    col, folder, db = collection
    report = run(col, folder, missing={1: {"gone.wav"}}, remove_refs=False)
    assert not report.missing
    col.get_note.assert_not_called()
    col.update_notes.assert_not_called()


def test_repeated_media_only_edits_the_affected_field_and_never_trashes_the_file(collection):
    col, folder, db = collection
    (folder / "voice.mp3").write_bytes(b"recording")
    sound = "[sound:voice.mp3]"
    db.executemany(
        "insert into notes values(?, ?)",
        [(1, f"{sound}\x1f{sound}text{sound}{sound}"), (2, f"{sound}\x1f{sound}")],
    )
    report = run(col, folder, repeated={1, 2})
    assert report.notes == 1 and report.repeated == 2
    col.update_notes.assert_called_once()
    (saved,) = col.update_notes.call_args.args
    assert [note.fields for note in saved] == [[sound, sound + "text"]]
    col.media.trash_files.assert_not_called()
    assert (folder / "voice.mp3").read_bytes() == b"recording"


def test_prune_lines_in_same_save_only_for_confirmed_removals(collection):
    col, folder, db = collection
    (folder / "bad.jpg").touch()
    (folder / "arrived.mp3").write_bytes(b"restored")
    (folder / "keep.mp3").write_bytes(b"voice")
    front = "front<br><br><span></span>"
    sound = "[sound:keep.mp3]"
    back = (
        f'{sound}<br><i><img src=bad.jpg></i><br>[sound:lost.mp3]<br>'
        f'<b>{sound}</b><br><span>[sound:arrived.mp3]</span>'
    )
    db.execute("insert into notes values(1, ?)", (front + "\x1f" + back,))
    result = run(col, folder, missing={1: {"lost.mp3", "arrived.mp3"}}, repeated={1})
    assert result.notes == 1 and result.repeated == 1 and result.missing == {"lost.mp3"}
    col.update_notes.assert_called_once()
    assert col.update_notes.call_args.args[0][0].fields == [
        front,
        sound + "<br><span>[sound:arrived.mp3]</span>",
    ]
