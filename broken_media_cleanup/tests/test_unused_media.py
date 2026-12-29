from __future__ import annotations

import os
import sqlite3
import time
from threading import Event
from unittest.mock import Mock

import pytest

from broken_media_cleanup.unused_media import find_unused

_DAY = 86400


@pytest.fixture
def media(tmp_path):
    folder = tmp_path / "collection.media"
    folder.mkdir()
    db = sqlite3.connect(":memory:")
    db.execute("create table notes(id integer primary key, flds text, mod integer default 0)")
    col = Mock()
    col.db.all.side_effect = lambda sql, *args: db.execute(sql, args).fetchall()
    col.models.all.return_value = [
        {
            "css": "url(style.jpg)",
            "tmpls": [
                {"qfmt": '<img src="front.png">', "afmt": "[sound:back.mp3]"},
            ],
        }
    ]
    col.mod = 10
    yield folder, db, col
    db.close()


def write_files(folder, *names):
    for name in names:
        (folder / name).write_bytes(b"regular media")


def test_only_unused_media_after_reading_every_field_and_templates(media):
    folder, db, col = media
    write_files(
        folder,
        "front.png",
        "back.mp3",
        "style.jpg",
        "voice.mp3",
        "poster.png",
        "clip.webm",
        "猫 & 犬.jpg",
        "か\u3099.wav",
        "plain.ogg",
        "s.svg",
        "free.mp4",
    )
    db.executemany(
        "insert into notes values(?,?,?)",
        [
            (1, "text\x1f[sound:voice.mp3]", 1),
            (2, '<video poster="poster.png"><source src=clip.webm></video>', 2),
            (3, '<img src="猫%20&amp;%20犬.jpg">[sound:が.WAV]', 3),
            (4, "plain.ogg\x1f<object data='s.svg'>", int(time.time()) + 2 * _DAY),
        ],
    )
    result = find_unused(col, folder, Event(), synced_at=int(time.time()) + _DAY + 10)
    assert set(result.files) == {"free.mp4"}
    assert (folder / "free.mp4").exists()
    col.media.trash_files.assert_not_called()
    col.update_notes.assert_not_called()


def test_grace_period_and_protected_files(media):
    folder, db, col = media
    write_files(
        folder,
        "recent.jpg",
        "old.wav",
        "_static.jpg",
        ".hidden.mp3",
        "latex-hash.png",
        "latex-hash.svg",
        "font.ttf",
        "script.js",
        "shared.aac",
    )
    (folder / "sub.jpg").mkdir()
    (folder / "link.mp3").symlink_to(folder / "recent.jpg")
    os.link(folder / "shared.aac", folder / "copy.aac")
    os.utime(folder / "old.wav", (1, 1))
    now = int(time.time())
    assert not find_unused(col, folder, Event(), synced_at=now + _DAY - 10).files
    assert set(find_unused(col, folder, Event(), synced_at=now + _DAY + 10).files) == {
        "recent.jpg",
        "old.wav",
    }


def test_templates_styles_and_decoding_ambiguities_keep_media(media):
    folder, db, col = media
    write_files(folder, "card.mp3", "bg.jpg", "a&b%20c.png", "a&b c.png", "gone.wav")
    (folder / "_style.css").write_text("body { background: url(bg.jpg) }", encoding="utf-8")
    col.models.all.return_value[0]["tmpls"][0]["afmt"] = "[sound:{{Word}}.mp3]"
    db.execute("insert into notes(id, flds) values(1, ?)", ('<img src="a&amp;b%20c.png">',))
    result = find_unused(col, folder, Event(), synced_at=int(time.time()) + _DAY + 10)
    assert set(result.files) == {"gone.wav"}


def test_scans_all_note_ids_and_batches_before_any_file_is_eligible(media):
    folder, db, col = media
    write_files(folder, "legacy.png", "last.mp3", "gone.mp3")
    db.execute("insert into notes(id, flds) values(0, 'legacy.png')")
    db.executemany("insert into notes(id, flds) values(?, 'term')", [(n,) for n in range(1, 3000)])
    db.execute("insert into notes(id, flds) values(3000, '[sound:last.mp3]')")
    result = find_unused(col, folder, Event(), synced_at=int(time.time()) + _DAY + 10)
    assert set(result.files) == {"gone.mp3"}
    assert col.db.all.call_count > 1


def test_cancellation_discards_unused_results(media):
    folder, db, col = media
    write_files(folder, "uncertain.jpg")
    stop = Event()
    col.db.all.side_effect = lambda *_: stop.set() or []
    assert not find_unused(col, folder, stop, synced_at=int(time.time()) + _DAY + 10).files


def test_unreadable_stylesheet_prevents_unused_cleanup(media):
    folder, db, col = media
    write_files(folder, "uncertain.jpg")
    (folder / "broken.css").write_bytes(b"\xff\xfe")
    assert not find_unused(col, folder, Event(), synced_at=int(time.time()) + _DAY + 10).files


def test_css_escapes_keep_stylesheet_template_and_inline_media(media):
    folder, db, col = media
    write_files(
        folder, "background image.jpg", "猫 icon.png", "foo(bar).svg", "inline.gif", "free.jpg"
    )
    (folder / "_style.css").write_text(
        r".card { background: url(background\ image.jpg) }", encoding="utf-8"
    )
    model = col.models.all.return_value[0]
    model["css"] = r'.card { background: url("\00732b %20icon\2e png") }'
    model["tmpls"][0]["qfmt"] = r'<style>div {background:url(foo\(bar\).svg)}</style>'
    db.execute(
        "insert into notes(id, flds) values(1, ?)", (r'<i style="background:url(inline\2e gif)">',)
    )
    result = find_unused(col, folder, Event(), synced_at=int(time.time()) + _DAY + 10)
    assert set(result.files) == {"free.jpg"}
