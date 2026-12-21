"""Tests for graph.export_history module."""

import gzip
import json
from datetime import datetime
from unittest.mock import patch

from graph import export_history


def _ms(year, month, day, hour, minute=0):
    return int(datetime(year, month, day, hour, minute).timestamp() * 1000)


def _write_gz(path, data):
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump(data, f)


def test_is_review_entry_filters_reschedules_and_zero_ease():
    assert export_history._is_review_entry({'type': 0, 'ease': 3}) is True
    assert export_history._is_review_entry({'type': 1, 'ease': 4}) is True
    assert export_history._is_review_entry({'type': 2, 'ease': 1}) is True
    assert export_history._is_review_entry({'type': 4, 'ease': 0}) is False
    assert export_history._is_review_entry({'type': 4, 'ease': 3}) is False
    assert export_history._is_review_entry({'type': 1, 'ease': 0}) is False


def test_process_reviews_rollover_and_reschedule_filtering(tmp_path):
    rf = tmp_path / '2026-12.json.gz'
    _write_gz(
        rf,
        [
            # 02:30 local -> belongs to previous Anki day with rollover=4
            {'id': _ms(2026, 12, 10, 2, 30), 'cid': 10, 'type': 1, 'ease': 3},
            # 04:30 local -> belongs to current Anki day with rollover=4
            {'id': _ms(2026, 12, 10, 4, 30), 'cid': 20, 'type': 1, 'ease': 4},
            # Manual reschedule -> ignored
            {'id': _ms(2026, 12, 10, 12, 0), 'cid': 30, 'type': 4, 'ease': 0},
        ],
    )
    cid_to_nid = {10: 100, 20: 200, 30: 300}
    nid_to_guid = {100: 'g1', 200: 'g2', 300: 'g3'}

    history = export_history._process_reviews([rf], cid_to_nid, nid_to_guid, rollover_hour=4)

    assert history == {'2026-12-09': {'g1'}, '2026-12-10': {'g2'}}


def test_process_reviews_custom_rollover_hour(tmp_path):
    rf = tmp_path / '2026-12.json.gz'
    _write_gz(rf, [{'id': _ms(2026, 12, 10, 2, 30), 'cid': 10, 'type': 1, 'ease': 3}])

    history = export_history._process_reviews([rf], {10: 100}, {100: 'g1'}, rollover_hour=0)

    assert history == {'2026-12-10': {'g1'}}


def test_export_history_writes_sorted_deterministic_json(tmp_path):
    graph_dir = tmp_path / 'graph'
    anki_dir = tmp_path / 'data' / 'anki'
    reviews_dir = anki_dir / 'reviews'
    graph_dir.mkdir(parents=True)
    reviews_dir.mkdir(parents=True)

    notes_file = anki_dir / 'notes.json.gz'
    cards_file = anki_dir / 'cards.json.gz'
    _write_gz(
        notes_file,
        [
            {'id': 1, 'guid': 'z_guid'},
            {'id': 2, 'guid': 'a_guid'},
            {'id': 3, 'guid': 'm_guid'},
        ],
    )
    _write_gz(
        cards_file,
        [
            {'id': 10, 'nid': 1},
            {'id': 20, 'nid': 2},
            {'id': 30, 'nid': 3},
        ],
    )
    _write_gz(
        reviews_dir / '2026-12.json.gz',
        [
            {'id': _ms(2026, 12, 10, 10, 0), 'cid': 10, 'type': 1, 'ease': 3},
            {'id': _ms(2026, 12, 10, 11, 0), 'cid': 20, 'type': 1, 'ease': 4},
            {'id': _ms(2026, 12, 10, 12, 0), 'cid': 30, 'type': 4, 'ease': 0},
        ],
    )

    with (
        patch.object(export_history, 'BASE', tmp_path),
        patch.object(export_history, 'NOTES_FILE', notes_file),
        patch.object(export_history, 'CARDS_FILE', cards_file),
        patch.object(export_history, 'REVIEWS_DIR', reviews_dir),
        patch('sys.argv', ['export_history.py']),
    ):
        export_history.export_history()

    out = json.loads((graph_dir / 'history_data.json').read_text(encoding='utf-8'))
    assert out == {'dates': ['2026-12-10'], 'history': {'2026-12-10': ['a_guid', 'z_guid']}}


def test_export_history_public_custom_rollover_and_missing_mappings(tmp_path):
    graph_dir = tmp_path / 'graph'
    anki_dir = tmp_path / 'data' / 'anki'
    reviews_dir = anki_dir / 'reviews'
    graph_dir.mkdir(parents=True)
    reviews_dir.mkdir(parents=True)

    notes_file = anki_dir / 'notes.json.gz'
    cards_file = anki_dir / 'cards.json.gz'
    _write_gz(
        notes_file,
        [
            {'id': 1, 'guid': 'g1'},
            {'id': 2},  # missing guid -> ignored
        ],
    )
    _write_gz(
        cards_file,
        [
            {'id': 10, 'nid': 1},
            {'id': 20, 'nid': 999},  # unmapped nid -> ignored
            {'id': 30},  # missing nid -> ignored
        ],
    )
    _write_gz(
        reviews_dir / '2026-12.json.gz',
        [
            {'id': _ms(2026, 12, 10, 2, 0), 'cid': 10, 'type': 1, 'ease': 3},
            {'id': _ms(2026, 12, 10, 3, 0), 'cid': 20, 'type': 1, 'ease': 3},
            {'id': _ms(2026, 12, 10, 4, 0), 'cid': 999, 'type': 1, 'ease': 3},
        ],
    )

    with (
        patch.object(export_history, 'BASE', tmp_path),
        patch.object(export_history, 'NOTES_FILE', notes_file),
        patch.object(export_history, 'CARDS_FILE', cards_file),
        patch.object(export_history, 'REVIEWS_DIR', reviews_dir),
        patch('sys.argv', ['export_history.py', '--public', '--rollover-hour', '0']),
    ):
        export_history.export_history()

    out = json.loads((graph_dir / 'history_data_public.json').read_text(encoding='utf-8'))
    assert out == {'dates': ['2026-12-10'], 'history': {'2026-12-10': ['g1']}}


def test_export_history_explicit_kwargs(tmp_path):
    graph_dir = tmp_path / 'graph'
    anki_dir = tmp_path / 'data' / 'anki'
    reviews_dir = anki_dir / 'reviews'
    graph_dir.mkdir(parents=True)
    reviews_dir.mkdir(parents=True)
    notes_file = anki_dir / 'notes.json.gz'
    cards_file = anki_dir / 'cards.json.gz'
    _write_gz(notes_file, [{'id': 1, 'guid': 'g1'}])
    _write_gz(cards_file, [{'id': 10, 'nid': 1}])
    _write_gz(
        reviews_dir / '2026-12.json.gz',
        [{'id': _ms(2026, 12, 10, 2, 0), 'cid': 10, 'type': 1, 'ease': 3}],
    )

    with (
        patch.object(export_history, 'BASE', tmp_path),
        patch.object(export_history, 'NOTES_FILE', notes_file),
        patch.object(export_history, 'CARDS_FILE', cards_file),
        patch.object(export_history, 'REVIEWS_DIR', reviews_dir),
        patch('sys.argv', ['export_history.py']),
    ):
        export_history.export_history(is_public=True, rollover_hour=4)

    out = json.loads((graph_dir / 'history_data_public.json').read_text(encoding='utf-8'))
    assert out == {'dates': ['2026-12-09'], 'history': {'2026-12-09': ['g1']}}
