"""Tests for tools/prune_sync_caches.py."""

from __future__ import annotations

import importlib.util
import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    'prune_sync_caches', REPO_ROOT / 'tools' / 'prune_sync_caches.py'
)
assert _SPEC is not None and _SPEC.loader is not None
prune_sync_caches = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(prune_sync_caches)


def _make_repo(root: Path) -> Path:
    (root / '.git').mkdir(parents=True)
    return root


def _staging_dir(root: Path, name: str, age_hours: float, now: float) -> Path:
    staging = root / '.agents' / 'state' / name
    staging.mkdir(parents=True)
    old = now - age_hours * 3600
    probe = staging / 'probe.md'
    probe.write_text('# probe\n', encoding='utf-8')
    os.utime(probe, (old, old))
    os.utime(staging, (old, old))
    return staging


def test_check_lists_only_stale_known_dirs(tmp_path, capsys):
    now = time.time()
    repo = _make_repo(tmp_path / 'repo')
    stale = _staging_dir(repo, 'sibling-consolidate-sync', 72, now)
    _staging_dir(repo, 'sibling-sync', 1, now)
    harness_state = repo / '.agents' / 'state' / 'task.json'
    harness_state.write_text('{}', encoding='utf-8')

    assert prune_sync_caches.main(['check', '--roots', str(repo)]) == 0
    out = capsys.readouterr().out
    assert str(stale) in out
    assert '1 staging dir(s) across 1 repo(s)' in out
    assert stale.is_dir()


def test_prune_deletes_only_stale_known_dirs(tmp_path, capsys):
    now = time.time()
    repo = _make_repo(tmp_path / 'repo')
    stale = _staging_dir(repo, 'sibling-consolidate-sync', 72, now)
    fresh = _staging_dir(repo, 'sibling-sync', 1, now)

    assert prune_sync_caches.main(['prune', '--roots', str(repo)]) == 0
    out = capsys.readouterr().out
    assert '1 staging dir(s)' in out
    assert not stale.exists()
    assert fresh.is_dir()


def test_prune_ignores_unrelated_state_and_missing_dirs(tmp_path):
    now = time.time()
    repo = _make_repo(tmp_path / 'repo')
    _staging_dir(repo, 'sibling-sync', 1, now)
    (repo / '.agents' / 'state' / 'anki_cards.jsonl').write_text('{}\n', encoding='utf-8')

    assert prune_sync_caches.main(['prune', '--roots', str(repo)]) == 0
    assert (repo / '.agents' / 'state' / 'anki_cards.jsonl').is_file()
    assert (repo / '.agents' / 'state' / 'sibling-sync').is_dir()


def test_non_git_root_is_skipped(tmp_path, capsys):
    not_a_repo = tmp_path / 'not-a-repo'

    assert prune_sync_caches.main(['check', '--roots', str(not_a_repo)]) == 0
    captured = capsys.readouterr()
    assert f'skipped (not a git repo): {not_a_repo}' in captured.err
    assert '0 staging dir(s) across 0 repo(s)' in captured.out
