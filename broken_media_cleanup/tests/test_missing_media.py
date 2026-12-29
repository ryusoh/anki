from __future__ import annotations

import sqlite3
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from broken_media_cleanup.missing_media import find_references


@pytest.fixture
def media(tmp_path):
    folder = tmp_path / "collection.media"
    folder.mkdir()
    db = sqlite3.connect(":memory:")
    db.execute("create table notes(id integer primary key, flds text, mod integer default 0)")
    col = Mock()
    col.db.all.side_effect = lambda sql, *args: db.execute(sql, args).fetchall()
    yield folder, db, col
    db.close()


def test_discovers_only_unambiguous_local_media_references(media):
    folder, db, col = media
    (folder / "present.mp3").touch()
    (folder / "photo 1.png").touch()
    (folder / "か\u3099.jpg").touch()
    (folder / "broken-link.wav").symlink_to(folder / "elsewhere")
    db.executemany(
        "insert into notes (id, flds) values(?, ?)",
        [
            (1, "word\x1f[sound:present.mp3][sound:gone*.mp3][sound:gone*.mp3]"),
            (2, """<img src="photo%201.png"><IMG SRC='missing%20image.jpg'>"""),
            (3, """<audio><source src=clip.ogg></audio><video poster="a&amp;b.png"></video>"""),
            (4, '<img src="が.jpg">[sound:PRESENT.mp3][sound:broken-link.wav]'),
            (5, '<img src="https://example.org/x.png"><img src="//example.org/y.jpg">'),
            (6, '[sound:../local.wav][sound:_static.mp3][sound:.secret.mp3][sound:{{word}}.mp3]'),
            (7, '<img src="data:image/png;base64,AA"><img src="file:///a.png">[sound:x.txt]'),
            (8, '<!-- [sound:example.mp3] --><div data-src="example.jpg">gone*.mp3</div>'),
            (9, '<img src="photo%201.png?cache=1"><img src="photo%201.png#part">'),
            (10, '<a href="x.mp3">x.mp3</a><script>let eg = "[sound:abc.mp3]"</script>'),
            (11, '<object data="absent.webm">fallback</object>'),
        ],
    )
    assert find_references(col, folder, Event(), synced_at=1).missing == {
        1: {"gone*.mp3"},
        2: {"missing image.jpg"},
        3: {"clip.ogg", "a&b.png"},
        11: {"absent.webm"},
    }
    col.get_note.assert_not_called()
    col.update_notes.assert_not_called()


def test_lookup_error_is_not_evidence_of_absence(media, monkeypatch):
    folder, db, col = media
    db.execute("insert into notes (id, flds) values (1,'[sound:locked.mp3]')")
    original = Path.lstat

    def denied(path):
        if path.name == "locked.mp3":
            raise PermissionError
        return original(path)

    monkeypatch.setattr(Path, "lstat", denied)
    assert not find_references(col, folder, Event(), synced_at=1).missing


def test_cancel_discards_the_partial_inventory(media):
    folder, db, col = media
    stop = Event()
    col.db.all.side_effect = lambda *_: stop.set() or [(1, "[sound:missing.mp3]")]
    assert not find_references(col, folder, stop, synced_at=1).missing


def test_read_notes_in_batches(media):
    folder, db, col = media
    db.executemany(
        "insert into notes (id, flds) values (?,?)", [(n, "no media") for n in range(1, 5001)]
    )
    db.execute("insert into notes (id, flds) values(5001,'[sound:last.wav]')")
    assert find_references(col, folder, Event(), synced_at=1).missing == {5001: {"last.wav"}}
    assert 1 < col.db.all.call_count < 12


def test_sync_does_not_authorize_cleanup_of_newer_references(media):
    folder, db, col = media
    db.executemany(
        "insert into notes values (?, ?, ?)",
        [(1, "[sound:old.mp3]", 49), (2, "[sound:current.mp3]", 50), (3, "[sound:new.mp3]", 51)],
    )
    assert find_references(col, folder, Event(), synced_at=50).missing == {1: {"old.mp3"}}


def test_ambiguous_filename_encodings_are_preserved(media):
    folder, db, col = media
    (folder / "real%20image.jpg").touch()
    (folder / "real audio.mp3").touch()
    db.executemany(
        "insert into notes (id, flds) values (?, ?)",
        [
            (1, '<img src="real%20image.jpg">[sound:real%20audio.mp3]'),
            (2, '<img src="bad%FFname.png">[sound:https%3A%2F%2Fhost%2Ffile.mp3]'),
            (3, '<img src=" missing.jpg">[sound: _static.ogg]'),
        ],
    )
    assert not find_references(col, folder, Event(), synced_at=1).missing


def test_discover_repeated_references_per_field_during_missing_scan(media):
    folder, db, col = media
    (folder / "image 1.png").touch()
    (folder / "sound.mp3").touch()
    db.executemany(
        "insert into notes values(?, ?, ?)",
        [
            (1, '[sound:sound.mp3]\x1f[sound:sound.mp3]', 0),
            (2, '<img src="image%201.png"><img src="image 1.png">[sound:gone.mp3]', 0),
            (3, '[sound:sound.mp3][sound:sound.mp3]', 1),
            (4, 'front\x1f[sound:sound.mp3] ... [sound:sound.mp3]', 0),
        ],
    )
    found = find_references(col, folder, Event(), synced_at=1, check_repeated=True)
    assert found.missing == {2: {"gone.mp3"}}
    assert found.repeated == {2, 4}
    col.db.all.assert_called_once()
    col.get_note.assert_not_called()
