from __future__ import annotations

import os
import sqlite3
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from broken_media_cleanup.cleanup import Scan
from broken_media_cleanup.notes import clean_collection
from broken_media_cleanup.unused_media import find_unused


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "collection.media"
    folder.mkdir()
    trash = tmp_path / "media.trash"
    trash.mkdir()
    index = sqlite3.connect(tmp_path / "collection.media.db2")
    index.execute("create table media(fname text primary key, csum text)")
    db = sqlite3.connect(":memory:")
    db.execute("create table notes(id integer primary key, flds text)")
    col = Mock()
    col.mod = 10
    col.models.all.return_value = [{"css": "", "tmpls": []}]
    col.db.all.side_effect = lambda sql, *args: db.execute(sql, args).fetchall()
    col.media.trash_files.side_effect = lambda names: (folder / names[0]).rename(trash / names[0])

    def add(name, content=b"same bytes", group="candidate"):
        (folder / name).write_bytes(content)
        index.execute("insert into media values (?, ?)", (name, group))
        index.commit()

    def read(nid):
        fields = db.execute("select flds from notes where id=?", (nid,)).fetchone()[0]
        return SimpleNamespace(id=nid, fields=fields.split("\x1f"), mod=1)

    def save(notes):
        db.executemany(
            "update notes set flds=? where id=?", [("\x1f".join(n.fields), n.id) for n in notes]
        )
        col.mod += 1
        return Mock()

    col.get_note.side_effect = read
    col.update_notes.side_effect = save
    yield col, db, folder, add
    db.close()
    index.close()


def discover(col, folder):
    return find_unused(col, folder, Event(), synced_at=int(time.time()) + 86500, deduplicate=True)


def test_most_references_then_shortest_then_alphabetical(library):
    col, db, folder, add = library
    for name in ("a.mp3", "most used.mp3", "z.mp3"):
        add(name)
    for name in ("b.jpg", "a.jpg", "long.jpg"):
        add(name, b"one image", "image")
    db.executemany(
        "insert into notes values(?, ?)",
        [
            (1, "[sound:a.mp3][sound:z.mp3]\x1f[sound:most used.mp3][sound:most used.mp3]"),
            (2, '<img src="long.jpg"><img src="b.jpg"><img src="a.jpg">'),
        ],
    )
    plan = discover(col, folder)
    assert plan.duplicate_plan.redirects == {
        "a.mp3": "most used.mp3",
        "z.mp3": "most used.mp3",
        "b.jpg": "a.jpg",
        "long.jpg": "a.jpg",
    }
    assert not plan.files
    col.update_notes.assert_not_called()
    col.media.trash_files.assert_not_called()


@pytest.mark.parametrize(
    "case", ["different_bytes", "css", "template", "text", "link", "recent", "disabled"]
)
def test_ambiguous_or_protected_files_stay_put(library, case):
    col, db, folder, add = library
    add("a.mp3")
    add("other.mp3", b"diff bytes" if case == "different_bytes" else b"same bytes")
    db.execute("insert into notes values(1, '[sound:other.mp3][sound:a.mp3]')")
    if case == "css":
        (folder / "_style.css").write_text("url(other.mp3)")
    if case == "template":
        col.models.all.return_value[0]["tmpls"] = [{"afmt": "[sound:other.mp3]"}]
    if case == "text":
        db.execute("insert into notes values(2, 'plain other.mp3')")
    if case == "link":
        os.link(folder / "other.mp3", folder / "linked.mp3")
    result = find_unused(
        col,
        folder,
        Event(),
        synced_at=int(time.time()) + (0 if case == "recent" else 86500),
        deduplicate=case != "disabled",
    )
    assert not result.duplicate_plan.redirects


def run(col, folder, inventory, stop=None):
    return clean_collection(
        col,
        Scan(folder, time.time()),
        stop or Event(),
        unused=inventory,
        synced_at=int(time.time()) + 86500,
    )


@pytest.fixture
def pair(library):
    col, db, folder, add = library
    add("saved.jpg")
    add("copy of saved.jpg")
    db.executemany(
        "insert into notes values(?, ?)",
        [
            (1, '<img src="saved.jpg"><img src="saved.jpg">'),
            (2, 'term\x1f<img src="copy%20of%20saved.jpg" width="80">'),
            (3, "<img src='copy of saved.jpg'>"),
        ],
    )
    return col, db, folder, discover(col, folder)


def test_batch_redirects_are_saved_before_trash(pair):
    col, db, folder, inventory = pair
    move = col.media.trash_files.side_effect

    def check(names):
        assert not db.execute("select 1 from notes where flds like '%copy%'").fetchall()
        move(names)

    col.media.trash_files.side_effect = check
    result = run(col, folder, inventory)
    assert result.duplicates == {"copy of saved.jpg": "saved.jpg"}
    assert not result.files and not result.unused
    assert result.notes == 2
    col.update_notes.assert_called_once()
    assert col.get_note(2).fields == ["term", '<img src="saved.jpg" width="80">']
    assert col.get_note(3).fields == ["<img src='saved.jpg'>"]
    assert (folder / "saved.jpg").read_bytes() == b"same bytes"
    assert (folder.parent / "media.trash" / "copy of saved.jpg").read_bytes() == b"same bytes"
    assert not discover(col, folder).duplicate_plan.redirects


def test_same_field_redirects_collapse_before_one_save_and_trash(library):
    col, db, folder, add = library
    add("a.mp3")
    add("other.mp3")
    db.execute("insert into notes values(1, '[sound:other.mp3]word[sound:a.mp3]')")
    report = clean_collection(
        col,
        Scan(folder, time.time()),
        Event(),
        unused=discover(col, folder),
        synced_at=int(time.time()) + 86500,
        repeated=set(),
    )
    assert report.repeated == 1
    assert report.duplicates == {"other.mp3": "a.mp3"}
    assert col.get_note(1).fields == ["[sound:a.mp3]word"]
    col.update_notes.assert_called_once()


@pytest.mark.parametrize("case", ["keeper", "source", "collision", "edited", "cancel"])
def test_changed_pair_or_collection_aborts_redirects(pair, case):
    col, db, folder, inventory = pair
    stop = Event()
    if case == "keeper":
        (folder / "saved.jpg").unlink()
    elif case == "source":
        (folder / "copy of saved.jpg").write_bytes(b"new bytes")
    elif case == "collision":
        (folder.parent / "media.trash" / "copy of saved.jpg").touch()
    elif case == "edited":
        col.mod += 1
    else:
        stop.set()
    run(col, folder, inventory, stop)
    col.update_notes.assert_not_called()
    col.media.trash_files.assert_not_called()


@pytest.mark.parametrize("case", ["failed_save", "noop", "cancel", "keeper_lost"])
def test_keep_source_if_write_unconfirmed_or_keeper_lost(pair, case):
    col, db, folder, inventory = pair
    stop = Event()
    if case == "failed_save":
        col.update_notes.side_effect = RuntimeError("failed update")
        with pytest.raises(RuntimeError):
            run(col, folder, inventory)
    else:
        save = col.update_notes.side_effect

        def interrupted(notes):
            if case == "noop":
                return Mock()
            result = save(notes)
            if case == "cancel":
                stop.set()
            if case == "keeper_lost":
                (folder / "saved.jpg").unlink()
            return result

        col.update_notes.side_effect = interrupted
        run(col, folder, inventory, stop)
    col.update_notes.assert_called_once()
    col.media.trash_files.assert_not_called()
    assert (folder / "copy of saved.jpg").exists()


def test_one_note_update_combines_missing_unused_damaged_and_duplicates(library):
    col, db, folder, add = library
    add("a.mp3")
    add("duplicate.mp3")
    add("unused.png", b"spare", "unreferenced")
    add("bad.jpg", b"", "broken")
    db.execute(
        "insert into notes values(1, ?)",
        ('front\x1f[sound:duplicate.mp3]<img src="bad.jpg">[sound:missing.mp3][sound:a.mp3]',),
    )
    col.db.list.return_value = [1]
    damaged = Scan(folder, time.time(), {"bad.jpg": ((folder / "bad.jpg").lstat(), "空")})
    report = clean_collection(
        col,
        damaged,
        Event(),
        synced_at=int(time.time()) + 86500,
        missing={1: {"missing.mp3"}},
        unused=discover(col, folder),
    )
    col.update_notes.assert_called_once()
    assert col.get_note(1).fields == ["front", "[sound:a.mp3][sound:a.mp3]"]
    assert report.notes == 1
    assert report.missing == {"missing.mp3"} and set(report.files) == {"bad.jpg"}
    assert report.unused == {"unused.png"}
    assert report.duplicates == {"duplicate.mp3": "a.mp3"}
    assert {file.name for file in folder.iterdir()} == {"a.mp3"}


def test_missing_media_index_does_not_create_one_or_guess(library):
    col, db, folder, add = library
    add("a.mp3")
    add("b.mp3")
    db.execute("insert into notes values(1, '[sound:a.mp3][sound:b.mp3]')")
    index = folder.parent / "collection.media.db2"
    index.rename(folder.parent / "old.db2")
    assert not discover(col, folder).duplicate_plan.redirects
    assert not index.exists()


def test_skip_if_a_reference_cannot_be_rewritten(pair):
    col, db, folder, inventory = pair
    db.execute("update notes set flds='copy of saved.jpg' where id=2")
    report = run(col, folder, inventory)
    assert not report.duplicates
    col.media.trash_files.assert_not_called()
    assert (folder / "copy of saved.jpg").exists()


def test_duplicate_inventory_opens_only_a_private_copy(pair, monkeypatch):
    col, _, folder, _ = pair
    original = sqlite3.connect
    sources = []

    def connect(path, **kwargs):
        sources.append(path)
        return original(path, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    assert discover(col, folder).duplicate_plan.redirects
    assert sources and all(folder.parent.as_uri() not in path for path in sources)
