from __future__ import annotations

import os
import time
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from broken_media_cleanup.cleanup import move_to_trash, scan


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "collection.media"
    root.mkdir()
    return root


def inspect(folder):
    return scan(folder, Event(), cutoff=time.time() + 60)


def test_only_direct_unprotected_media_go_to_anki_trash(folder):
    broken = {"空.JPG": b"", "a.Mp3": b"404 Not Found", "video.webm": bytes(130000)}
    for name, data in broken.items():
        (folder / name).write_bytes(data)
    for name in ["_template.wav", ".hidden.gif", "script.js", "font.ttf", "file", "foo.jpg.tmp"]:
        (folder / name).touch()
    (folder / "renamed.mp3").write_bytes(b"\x00" * 4096 + b"sound")
    (folder / "sub.jpg").mkdir()
    (folder / "sub.jpg" / "pic.png").touch()
    (folder / "link.wav").symlink_to(folder / "font.ttf")
    os.link(folder / "font.ttf", folder / "copy.wav")
    result = inspect(folder)
    assert set(result.files) == set(broken)
    assert result.skipped == 0
    assert all((folder / name).exists() for name in broken)

    trash = folder.parent / "media.trash"
    trash.mkdir()

    def move(names):
        for name in names:
            (folder / name).rename(trash / name)

    report = move_to_trash(result, move, Event())
    assert set(report.files) == set(broken)
    assert {path.name: path.read_bytes() for path in trash.iterdir()} == broken
    assert (folder / "sub.jpg" / "pic.png").exists()
    assert not inspect(folder).files


def test_skip_recent_files_and_rescan_changes_only(folder):
    (folder / "fresh.wav").touch()
    assert not scan(folder, Event()).files
    assert not scan(folder, Event(), since=time.time() + 1, cutoff=time.time() + 60).files


def test_changed_vanished_and_colliding_files_are_preserved(folder):
    for name in ("gone.mp3", "changed.mp4", "old.jpg", "link.png", "replaced.mp3"):
        (folder / name).write_bytes(b"ID3")
    result = inspect(folder)
    assert len(result.files) == 5
    (folder / "changed.mp4").write_bytes(b"ID3audio")
    (folder / "new").write_bytes(b"abc")
    (folder / "new").replace(folder / "replaced.mp3")
    (folder / "gone.mp3").unlink()
    trash = folder.parent / "media.trash"
    trash.mkdir()
    (trash / "old.jpg").write_bytes(b"valuable")
    (trash / "link.png").symlink_to(trash / "missing")
    move = Mock()
    report = move_to_trash(result, move, Event())
    move.assert_not_called()
    assert not report.files
    assert report.skipped == 5


def test_ignores_symlinked_media_and_trash_directories(folder):
    (folder / "bad.png").touch()
    alias = folder.parent / "other.media"
    alias.symlink_to(folder, target_is_directory=True)
    with pytest.raises(OSError):
        inspect(alias)
    result = inspect(folder)
    (folder.parent / "media.trash").symlink_to(folder, target_is_directory=True)
    move = Mock()
    assert move_to_trash(result, move, Event()).skipped == 1
    move.assert_not_called()


def test_cancel_before_scan_or_delete(folder):
    (folder / "bad.flac").touch()
    stop = Event()
    stop.set()
    assert not scan(folder, stop, cutoff=time.time() + 60).files
    move = Mock()
    assert not move_to_trash(inspect(folder), move, stop).files
    move.assert_not_called()


def test_unreadable_file_does_not_prevent_other_cleanup(folder, monkeypatch):
    for name in ("locked.mp3", "broken.opus", "other.jpg"):
        (folder / name).touch()
    original = Path.open

    def read(path, *args, **kwargs):
        if path.name == "locked.mp3":
            raise PermissionError
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", read)
    result = inspect(folder)
    assert result.skipped == 1
    assert set(result.files) == {"broken.opus", "other.jpg"}
    trash = folder.parent / "media.trash"
    trash.mkdir()

    def move(names):
        if names == ["broken.opus"]:
            raise OSError("busy")
        (folder / names[0]).rename(trash / names[0])

    report = move_to_trash(result, move, Event())
    assert len(report.files) == 1
    assert report.skipped == 2
