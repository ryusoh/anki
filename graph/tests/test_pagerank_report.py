"""Tests for graph.pagerank_report module."""

import json
from unittest.mock import patch

from graph import pagerank_report


def test_format_deck_name_replaces_unit_separator():
    assert pagerank_report._format_deck_name('言語\x1f日語') == '言語::日語'
    assert pagerank_report._format_deck_name('金融') == '金融'


def test_build_link_counts_handles_long_and_short_keys():
    links = [
        {'source': 'a', 'target': 'b'},
        {'s': 'b', 't': 'c'},
        {'source': 'x'},  # missing target, ignored
    ]
    counts = pagerank_report.build_link_counts(links)
    assert counts['a'] == {'in': 0, 'out': 1}
    assert counts['b'] == {'in': 1, 'out': 1}
    assert counts['c'] == {'in': 1, 'out': 0}


def test_deduplicate_concepts_skips_truncated_labels():
    prefix = 'a' * 60
    connected = [
        {'id': '1', 'front': prefix, 'pagerank': 0.2, 'links_in': 2, 'links_out': 1},
        {'id': '2', 'front': prefix, 'pagerank': 0.1, 'links_in': 1, 'links_out': 1},
        {'id': '3', 'front': 'hello?', 'pagerank': 0.05, 'links_in': 1, 'links_out': 0},
        {'id': '4', 'front': 'Hello!', 'pagerank': 0.04, 'links_in': 1, 'links_out': 0},
    ]
    unique, collapsed = pagerank_report._deduplicate_concepts(connected)
    assert [c['id'] for c in unique] == ['1', '2', '3']
    assert collapsed == 1


def test_generate_report_formats_deck_precision_ties_dedup_and_escaping():
    nodes_by_id = {
        'n1': {
            'id': 'n1',
            'label': 'beta | one\ntwo',
            'deck': '言語\x1f日語',
            'pagerank': 0.00000123,
        },
        'n2': {'id': 'n2', 'label': 'alpha', 'deck': '言語\x1f日語', 'pagerank': 0.00000123},
        'n3': {'id': 'n3', 'label': 'alpha!', 'deck': '言語\x1f日語', 'pagerank': 0.00000123},
        'n4': {
            'id': 'n4',
            'label': '- *iso* <tag>\nline',
            'deck': '言語\x1f日語',
            'pagerank': 0.0000005,
        },
    }
    link_counts = {
        'n1': {'in': 2, 'out': 1},
        'n2': {'in': 5, 'out': 0},
        'n3': {'in': 1, 'out': 0},
    }

    report = pagerank_report.generate_report(
        '2026-12-10', ['n1', 'n2', 'n3', 'n4'], nodes_by_id, link_counts
    )

    assert '# PageRank Report — 2026-12-10 (4 notes reviewed)' in report
    assert 'Per-deck PageRank' in report
    assert '## 言語::日語 (4 notes)' in report
    assert '\x1f' not in report
    assert '1 duplicate collapsed' in report
    assert '0.00000123' in report
    # Tie on pagerank broken by links_in descending -> n2 (5) before n1 (2)
    assert report.index('| 1 | alpha |') < report.index('| 2 | beta \\| one two |')
    assert '- \\- \\*iso\\* \\<tag\\> line' in report


def test_generate_report_top_n_uses_notes_wording():
    nodes_by_id = {
        'n1': {'id': 'n1', 'label': 'term', 'deck': 'Deck', 'pagerank': 0.5},
        'n2': {'id': 'n2', 'label': 'iso', 'deck': 'Deck', 'pagerank': 0.1},
    }
    link_counts = {'n1': {'in': 1, 'out': 0}}

    report = pagerank_report.generate_report(None, ['n1', 'n2'], nodes_by_id, link_counts, top_n=5)

    assert 'All Time Top 5 (2 total notes in graph)' in report
    assert '### Top 5 Connected (by PageRank)' in report
    assert '### Isolated' not in report


def test_main_writes_latest_report(tmp_path):
    graph_file = tmp_path / 'graph_data.json'
    history_file = tmp_path / 'history_data.json'
    out_dir = tmp_path / 'out'
    graph_file.write_text(
        json.dumps(
            {
                'nodes': [{'id': 'n1', 'label': 'word', 'deck': 'A\x1fB', 'pagerank': 0.25}],
                'links': [{'source': 'n1', 'target': 'n2'}],
            }
        ),
        encoding='utf-8',
    )
    history_file.write_text(
        json.dumps({'dates': ['2026-12-10'], 'history': {'2026-12-10': ['n1']}}),
        encoding='utf-8',
    )

    with (
        patch.object(pagerank_report, 'GRAPH_FILE', graph_file),
        patch.object(pagerank_report, 'HISTORY_FILE', history_file),
        patch.object(pagerank_report, 'OUTPUT_DIR', out_dir),
        patch('sys.argv', ['pagerank_report.py']),
    ):
        pagerank_report.main()

    content = (out_dir / '2026-12-10.md').read_text(encoding='utf-8')
    assert '## A::B (1 notes)' in content
    assert '0.25000000' in content


def test_deduplicate_and_report_edge_cases():
    # Empty normalized concept (punctuation-only) is kept without deduplication.
    connected = [
        {'id': '1', 'front': '???', 'pagerank': 0.5, 'links_in': 1, 'links_out': 0},
        {'id': '2', 'front': '!!!', 'pagerank': 0.4, 'links_in': 1, 'links_out': 0},
    ]
    unique, collapsed = pagerank_report._deduplicate_concepts(connected)
    assert [c['id'] for c in unique] == ['1', '2']
    assert collapsed == 0

    # Unknown card id absent from nodes_by_id is skipped cleanly.
    report = pagerank_report.generate_report(
        '2026-12-10',
        ['missing', 'n1'],
        {'n1': {'id': 'n1', 'label': '#heading', 'deck': 'D', 'pagerank': 0.1}},
        {},
    )
    assert '(1 notes reviewed)' in report
    assert '- \\#heading' in report


def test_main_top_n_all_and_empty_dates(tmp_path):
    import pytest

    graph_file = tmp_path / 'graph_data.json'
    history_file = tmp_path / 'history_data.json'
    out_dir = tmp_path / 'out'
    graph_file.write_text(
        json.dumps(
            {
                'nodes': [
                    {'id': 'n1', 'label': 'one', 'deck': 'A', 'pagerank': 0.6},
                    {'id': 'n2', 'label': 'two', 'deck': 'A', 'pagerank': 0.3},
                    {'id': 'n3', 'label': 'three', 'deck': 'A', 'pagerank': 0.1},
                ],
                'links': [
                    {'source': 'n1', 'target': 'n2'},
                    {'source': 'n2', 'target': 'n3'},
                ],
            }
        ),
        encoding='utf-8',
    )
    history_file.write_text(
        json.dumps(
            {
                'dates': ['2026-12-08', '2026-12-09', '2026-12-10'],
                'history': {'2026-12-08': ['n1'], '2026-12-09': [], '2026-12-10': ['n2']},
            }
        ),
        encoding='utf-8',
    )

    with (
        patch.object(pagerank_report, 'GRAPH_FILE', graph_file),
        patch.object(pagerank_report, 'HISTORY_FILE', history_file),
        patch.object(pagerank_report, 'OUTPUT_DIR', out_dir),
        patch('sys.argv', ['pagerank_report.py', '--top', '2']),
    ):
        pagerank_report.main()
    top_content = (out_dir / 'top_2.md').read_text(encoding='utf-8')
    assert 'All Time Top 2 (3 total notes in graph)' in top_content
    assert '| 1 | one |' in top_content
    assert '| 2 | two |' in top_content
    assert 'three' not in top_content

    with (
        patch.object(pagerank_report, 'GRAPH_FILE', graph_file),
        patch.object(pagerank_report, 'HISTORY_FILE', history_file),
        patch.object(pagerank_report, 'OUTPUT_DIR', out_dir),
        patch('sys.argv', ['pagerank_report.py', '--all']),
    ):
        pagerank_report.main()
    assert (out_dir / '2026-12-08.md').exists()
    assert not (out_dir / '2026-12-09.md').exists()
    assert (out_dir / '2026-12-10.md').exists()

    history_file.write_text(json.dumps({'dates': [], 'history': {}}), encoding='utf-8')
    with (
        patch.object(pagerank_report, 'GRAPH_FILE', graph_file),
        patch.object(pagerank_report, 'HISTORY_FILE', history_file),
        patch.object(pagerank_report, 'OUTPUT_DIR', out_dir),
        patch('sys.argv', ['pagerank_report.py']),
        pytest.raises(SystemExit) as exc,
    ):
        pagerank_report.main()
    assert exc.value.code == 1
