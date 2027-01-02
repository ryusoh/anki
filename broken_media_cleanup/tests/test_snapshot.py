from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest

from broken_media_cleanup import snapshot as snapshots
from broken_media_cleanup.snapshot import SnapshotChanged, snapshot


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "collection.anki2"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            "create table col(mod integer); insert into col values(1);"
            "create table notes(id integer primary key, flds text);"
            "insert into notes values(1, 'abc');"
        )
    return path


def test_snapshot_includes_uncheckpointed_commits_and_cleans_up(source):
    with closing(sqlite3.connect(source)) as db:
        db.execute("pragma journal_mode=wal")
        db.execute("insert into notes values(2, '[sound:clip.mp3]')")
        db.execute("update col set mod=2")
        db.commit()
        assert Path(str(source) + "-wal").stat().st_size
        models = [{"css": "", "tmpls": [{"afmt": "[sound:clip.mp3]"}]}]
        with snapshot(str(source), 2, models, Event()) as view:
            temp = Path(view.db.all("pragma database_list")[0][2])
            assert temp != source and temp.exists()
            assert temp.parent.stat().st_mode & 0o077 == 0
            assert view.mod == 2
            assert view.models.all() == models
            assert view.db.list("select id from notes where flds regexp ?", r"clip\.mp3") == [2]
            assert view.db.all("select id, flds from notes where id > ?", 1) == [
                (2, "[sound:clip.mp3]")
            ]
            assert view.db.list("select 'Abc' = 'abc' collate unicase") == [1]
            with pytest.raises(sqlite3.OperationalError):
                view.db.all("delete from notes")
            db.execute("update notes set flds='new'")
            db.commit()
            assert view.db.list("select flds from notes where id=1") == ["abc"]
        assert not temp.parent.exists()
        assert db.execute("select count(*) from notes").fetchone() == (2,)


@pytest.mark.skipif(os.name != "posix", reason="POSIX fcntl locks are process-owned")
def test_source_posix_locks_survive_the_copy(source):
    import fcntl

    with source.open("r+b") as fd:
        fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with snapshot(str(source), 1, [], Event()):
            probe = """import fcntl, sys
with open(sys.argv[1], 'r+b') as handle:
    try:
        fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    sys.exit(1)
"""
            subprocess.run([sys.executable, "-c", probe, str(source)], check=True)


@pytest.mark.parametrize("case", ["stale", "cancelled", "journal", "missing"])
def test_unstable_collection_never_yields_results(source, case):
    stop = Event()
    if case == "cancelled":
        stop.set()
    if case == "journal":
        Path(str(source) + "-journal").write_bytes(b"active")
    if case == "missing":
        source.unlink()
    with (
        pytest.raises(SnapshotChanged),
        snapshot(str(source), 2 if case == "stale" else 1, [], stop),
    ):
        pytest.fail("unstable copy")


@pytest.mark.parametrize("case", ["write", "wal", "cancelled"])
def test_copy_race_discards_snapshot(source, monkeypatch, case):
    stop = Event()
    copy = snapshots._copy

    def change(src, dest):
        copy(src, dest)
        if case == "write":
            with closing(sqlite3.connect(source)) as db:
                db.execute("update notes set flds='changed'")
                db.commit()
        elif case == "wal":
            Path(str(source) + "-wal").touch()
        else:
            stop.set()

    monkeypatch.setattr(snapshots, "_copy", change)
    with pytest.raises(SnapshotChanged), snapshot(str(source), 1, [], stop):
        pytest.fail("interrupted copy")
