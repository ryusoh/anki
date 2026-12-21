import json
from unittest.mock import MagicMock, mock_open, patch

from graph.export_data import main


def test_export_data_main_relayout_success():
    import json
    from unittest.mock import mock_open, patch

    import graph.export_data

    test_data = {'nodes': [{'id': 'A'}, {'id': 'B'}], 'links': [{'source': 'A', 'target': 'B'}]}

    with patch('sys.argv', ['export_data.py', '--relayout']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch('builtins.open', mock_open(read_data=json.dumps(test_data))) as mock_file:
                # compute_layout is mocked, so the ProcessPoolExecutor path is never reached.
                with patch('graph.export_data.compute_layout') as mock_layout:
                    with patch('sys.exit', side_effect=SystemExit) as mock_exit:
                        mock_layout.return_value = {'A': (1, 2, 3), 'B': (4, 5, 6)}
                        with pytest.raises(SystemExit):
                            graph.export_data.main()
                        mock_exit.assert_called_with(0)
                        # Updated coordinates were written back out.
                        assert any(c.args and c.args[1] == 'w' for c in mock_file.call_args_list)


import concurrent.futures
from unittest.mock import MagicMock, mock_open, patch

import pytest

import graph.export_data


def test_find_changed_notes():
    notes = [
        {'guid': '1', 'deck': 'D1', 'mod': 100, 'flds': 'A'},
        {'guid': '2', 'deck': 'D1', 'mod': 100, 'flds': 'B'},
    ]
    assert graph.export_data.find_changed_notes(notes, None) is None
    assert graph.export_data.find_changed_notes(notes, {'version': 3}) is None
    assert (
        graph.export_data.find_changed_notes(
            notes, {'version': 5, 'output_file': 'other.json'}, output_file='test.json'
        )
        is None
    )

    cache = {'version': 5, 'decks': {'D1': {'1': 'somehash1', '2': 'somehash2'}}}
    with patch('graph.export_data.note_fingerprint', side_effect=['somehash1', 'somehash2']):
        changes_match = graph.export_data.find_changed_notes(notes, cache)
        assert len(changes_match) == 0

    cache2 = {'version': 5, 'decks': {'D1': {'1': 'oldhash1', '3': 'oldhash3'}}}
    with patch('graph.export_data.note_fingerprint', side_effect=['newhash1', 'somehash2']):
        changes_mod = graph.export_data.find_changed_notes(notes, cache2)
        assert 'D1' in changes_mod
        assert '1' in changes_mod['D1']['modified_guids']
        assert '2' in changes_mod['D1']['new_guids']
        assert '3' in changes_mod['D1']['removed_guids']


def test_compute_deck_layout_edge_cases():
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    g0 = nx.DiGraph()
    assert _compute_deck_layout(g0, 10) == {}

    g1 = nx.DiGraph()
    g1.add_node("A")
    assert _compute_deck_layout(g1, 10) == {"A": (0.0, 0.0)}


def test_compute_deck_layout_actual():
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    g = nx.DiGraph()
    g.add_node("A")
    g.add_node("B")
    g.add_edge("A", "B")

    with patch('graph.export_data.ForceAtlas2') as mock_fa2:
        mock_instance = MagicMock()
        mock_instance.forceatlas2_networkx_layout.return_value = {
            "A": (10.0, 10.0),
            "B": (20.0, 20.0),
        }
        mock_fa2.return_value = mock_instance
        layout = _compute_deck_layout(g, 10)
        assert "A" in layout
        assert "B" in layout


from unittest.mock import MagicMock, mock_open, patch

import pytest

import graph.export_data


def test_find_changed_notes():
    notes = [
        {'guid': '1', 'deck': 'D1', 'mod': 100, 'flds': 'A'},
        {'guid': '2', 'deck': 'D1', 'mod': 100, 'flds': 'B'},
    ]
    assert graph.export_data.find_changed_notes(notes, None) is None
    assert graph.export_data.find_changed_notes(notes, {'version': 3}) is None
    assert (
        graph.export_data.find_changed_notes(
            notes, {'version': 5, 'output_file': 'other.json'}, output_file='test.json'
        )
        is None
    )

    cache = {'version': 5, 'decks': {'D1': {'1': 'somehash1', '2': 'somehash2'}}}
    with patch('graph.export_data.note_fingerprint', side_effect=['somehash1', 'somehash2']):
        changes_match = graph.export_data.find_changed_notes(notes, cache)
        assert len(changes_match) == 0

    cache2 = {'version': 5, 'decks': {'D1': {'1': 'oldhash1', '3': 'oldhash3'}}}
    with patch('graph.export_data.note_fingerprint', side_effect=['newhash1', 'somehash2']):
        changes_mod = graph.export_data.find_changed_notes(notes, cache2)
        assert 'D1' in changes_mod
        assert '1' in changes_mod['D1']['modified_guids']
        assert '2' in changes_mod['D1']['new_guids']
        assert '3' in changes_mod['D1']['removed_guids']


def test_compute_deck_layout_edge_cases():
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    g0 = nx.DiGraph()
    assert _compute_deck_layout(g0, 10) == {}

    g1 = nx.DiGraph()
    g1.add_node("A")
    assert _compute_deck_layout(g1, 10) == {"A": (0.0, 0.0)}


def test_compute_deck_layout_actual():
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    g = nx.DiGraph()
    g.add_node("A")
    g.add_node("B")
    g.add_edge("A", "B")

    with patch('graph.export_data.ForceAtlas2') as mock_fa2:
        mock_instance = MagicMock()
        mock_instance.forceatlas2_networkx_layout.return_value = {
            "A": (10.0, 10.0),
            "B": (20.0, 20.0),
        }
        mock_fa2.return_value = mock_instance
        layout = _compute_deck_layout(g, 10)
        assert "A" in layout
        assert "B" in layout


def test_export_data_main_full():
    with patch('sys.argv', ['export_data.py', '--relayout']):
        with patch('pathlib.Path.exists', return_value=False):
            with patch('builtins.print'):
                with patch('sys.exit') as mock_exit:
                    mock_exit.side_effect = SystemExit
                    try:
                        graph.export_data.main()
                    except SystemExit:
                        pass
                    mock_exit.assert_called_with(1)


def test_deck_progress_truncates(capsys):
    import sys
    from unittest.mock import patch

    from graph.export_data import deck_progress

    written = []

    class MockStderr:
        def write(self, s):
            written.append(s)

        def flush(self):
            pass

    with patch('sys.stderr', MockStderr()):
        long_name = "A" * 60
        deck_progress(long_name, 1, 5, 100)
        assert any('A' * 30 in w and '…' in w for w in written)

    def test_strip_html_edge_cases(self):
        from graph.export_data import strip_html

        assert strip_html("") == ""
        assert strip_html("a &nbsp; b") == "a b"
        assert strip_html("a &amp; b") == "a & b"
        assert strip_html("a &lt; b &gt; c") == "a < b > c"
        assert strip_html("a &quot; b &#39; c &apos; d") == "a \" b ' c ' d"
        assert strip_html("a :: b\nc") == "a b c"
        long_str = "a" * 100
        assert len(strip_html(long_str)) == 60

    def test_note_fingerprint_length(self):
        from graph.export_data import note_fingerprint

        note = {'guid': '123', 'mod': 456, 'deck': 'Default'}
        fp = note_fingerprint(note)
        assert isinstance(fp, str)
        assert len(fp) == 12

    def test_deck_progress(self):
        from unittest.mock import MagicMock, patch

        from graph.export_data import deck_progress

        with patch('graph.export_data.progress_bar') as mock_progress_bar:
            deck_progress("Short", 0, 10, 100)
            mock_progress_bar.assert_called_with(1, 10, 'Refs: Short (100 notes)')

            long_name = "A" * 50
            deck_progress(long_name, 1, 10, 50)
            mock_progress_bar.assert_called_with(2, 10, f'Refs: {"A"*30}… (50 notes)')

    def test_compute_deck_layout_empty(self):
        import networkx as nx

        from graph.export_data import _compute_deck_layout

        g_empty = nx.DiGraph()
        assert _compute_deck_layout(g_empty, 10) == {}

        g_one = nx.DiGraph()
        g_one.add_node("A")
        assert _compute_deck_layout(g_one, 10) == {"A": (0.0, 0.0)}

    def test_compute_deck_layout_multiple(self):
        from unittest.mock import MagicMock, patch

        import networkx as nx

        from graph.export_data import _compute_deck_layout

        g_two = nx.DiGraph()
        g_two.add_node("A")
        g_two.add_node("B")
        with patch('graph.export_data.ForceAtlas2') as mock_fa2:
            mock_instance = MagicMock()
            mock_instance.forceatlas2_networkx_layout.return_value = {
                "A": (10.0, 10.0),
                "B": (20.0, 20.0),
            }
            mock_fa2.return_value = mock_instance

            layout = _compute_deck_layout(g_two, 10)

            assert "A" in layout
            assert layout["A"][0] < 0
            assert layout["B"][0] > 0


# Added tests to cover gaps in caching, layout, and HTML stripping
def test_find_changed_notes_different_output_file():
    from graph.export_data import find_changed_notes

    cache = {'version': 5, 'output_file': 'some_file.json', 'decks': {}}
    assert find_changed_notes([], cache, output_file='other_file.json') is None


def test_find_changed_notes_cache_version_mismatch():
    from graph.export_data import find_changed_notes

    assert find_changed_notes([], {'version': 3, 'decks': {}}) is None
    assert find_changed_notes([], {'version': 4, 'decks': {}}) is None


def test_compute_deck_layout_single_node():
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    G = nx.Graph()
    G.add_node('1', deck='A')
    layout = _compute_deck_layout(G, 10)
    assert layout == {'1': (0.0, 0.0)}


@patch('graph.export_data.ForceAtlas2')
def test_compute_deck_layout_multiple_nodes_extra(mock_fa2):
    import networkx as nx

    from graph.export_data import _compute_deck_layout

    G = nx.Graph()
    G.add_node('1', deck='A')
    G.add_node('2', deck='A')

    mock_fa2_instance = MagicMock()
    mock_fa2.return_value = mock_fa2_instance
    mock_fa2_instance.forceatlas2_networkx_layout.return_value = {
        '1': (1.0, 1.0),
        '2': (-1.0, -1.0),
    }

    layout = _compute_deck_layout(G, 10)
    assert '1' in layout and '2' in layout


# Run the layout pool in-process (threads) so the ForceAtlas2 patch below applies.
# A real ProcessPoolExecutor spawns workers that re-import graph.export_data and
# fail on `from fa2_modified import ForceAtlas2` (fa2_modified is not installed in CI).
@patch('concurrent.futures.ProcessPoolExecutor', concurrent.futures.ThreadPoolExecutor)
@patch('graph.export_data.ForceAtlas2')
def test_compute_layout(mock_fa2):
    import networkx as nx

    from graph.export_data import compute_layout

    G = nx.Graph()
    G.add_node('1', deck='A')
    G.add_node('2', deck='A')
    G.add_node('3', deck='B')

    mock_fa2_instance = MagicMock()
    mock_fa2.return_value = mock_fa2_instance
    mock_fa2_instance.forceatlas2_networkx_layout.return_value = {
        '1': (1.0, 1.0),
        '2': (-1.0, -1.0),
        '3': (0.0, 0.0),
    }

    layout = compute_layout(G, iterations=1)
    assert '1' in layout
    assert '2' in layout
    assert '3' in layout
    assert len(layout['1']) == 3


def test_progress_bar_complete(capsys):
    from graph.export_data import progress_bar

    progress_bar(10, 10)
    captured = capsys.readouterr()
    assert "\n" in captured.err


def test_deck_progress_truncates(capsys):
    from graph.export_data import deck_progress

    long_name = "A" * 40
    deck_progress(long_name, 1, 2, 100)
    captured = capsys.readouterr()
    assert "A" * 30 + "…" in captured.err


def test_strip_html_basic():
    from graph.export_data import strip_html

    assert strip_html("Hello <b>world</b>") == "Hello world"
    assert strip_html("") == ""


def test_note_fingerprint():
    from graph.export_data import note_fingerprint

    note = {'guid': 'abc', 'mod': '123', 'flds': 'val', 'deck': 'Default'}
    res = note_fingerprint(note)
    assert len(res) == 12


@patch('pathlib.Path.exists', return_value=False)
def test_load_cache_no_file(mock_exists):
    from graph.export_data import load_cache

    assert load_cache() is None


@patch('pathlib.Path.exists', return_value=True)
def test_load_cache_json_error(mock_exists):
    from graph.export_data import load_cache

    m = mock_open(read_data="invalid json")
    with patch('builtins.open', m):
        assert load_cache() is None


@patch('pathlib.Path.exists', return_value=True)
def test_load_cache_success(mock_exists):
    from graph.export_data import load_cache

    m = mock_open(read_data='{"version": 4}')
    with patch('builtins.open', m):
        assert load_cache() == {"version": 4}


def test_save_cache():
    from graph.export_data import save_cache

    notes = [{'guid': 'abc', 'deck': 'D1'}]
    m = mock_open()
    with patch('builtins.open', m):
        save_cache(notes, 1, 1, output_file='out.json')
        m.assert_called_once()
        calls = m().write.call_args_list
        written_data = "".join([c[0][0] for c in calls])
        assert 'out.json' in written_data


def test_find_changed_notes_all_changes():
    from graph.export_data import find_changed_notes

    cache = {'version': 5, 'decks': {'D1': {'1': 'a', '2': 'b'}, 'D2': {'3': 'c'}}}
    notes = [{'guid': '1', 'deck': 'D1'}, {'guid': '4', 'deck': 'D1'}]

    with patch('graph.export_data.note_fingerprint', return_value='z'):
        changes = find_changed_notes(notes, cache)
        assert 'D1' in changes
        assert '1' in changes['D1']['modified_guids']
        assert '4' in changes['D1']['new_guids']
        assert '2' in changes['D1']['removed_guids']

        assert 'D2' in changes
        assert '3' in changes['D2']['removed_guids']


def test_find_changed_notes_no_changes():
    from graph.export_data import find_changed_notes

    cache = {'version': 5, 'decks': {'D1': {'1': 'z'}}}
    notes = [{'guid': '1', 'deck': 'D1'}]
    with patch('graph.export_data.note_fingerprint', return_value='z'):
        changes = find_changed_notes(notes, cache)
        assert changes == {}


def test_export_data_cache_no_changes():
    with patch('sys.argv', ['export_data.py']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch(
                'graph.export_data.load_cache',
                return_value={'node_count': 1, 'link_count': 1, 'last_checksums': {}},
            ):
                with patch('graph.export_data.find_changed_notes', return_value={}):
                    with patch('gzip.open', mock_open(read_data='[]')):
                        with patch(
                            'builtins.open', mock_open(read_data='{"nodes": [], "links": []}')
                        ):
                            with patch('sys.exit') as mock_exit:
                                main()
                                mock_exit.assert_called_with(0)


def test_export_data_incremental():
    test_notes = [{'guid': 'N1', 'deck': 'Deck A', 'flds': 'front\x1fback', 'mod': 123}]
    changes = {'Deck A': {'new_guids': {'N1'}, 'modified_guids': set(), 'removed_guids': set()}}

    with patch('sys.argv', ['export_data.py']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch(
                'graph.export_data.load_cache',
                return_value={'node_count': 1, 'link_count': 1, 'last_checksums': {}},
            ):
                with patch('graph.export_data.find_changed_notes', return_value=changes):
                    existing_data = json.dumps({'nodes': [], 'links': []})

                    def mock_open_file(*args, **kwargs):
                        if 'notes.json.gz' in str(args[0]):
                            return mock_open(read_data=json.dumps(test_notes))(*args, **kwargs)
                        return mock_open(read_data=existing_data)(*args, **kwargs)

                    with patch('builtins.open', mock_open(read_data=existing_data)):
                        with patch(
                            'graph.references.find_references_incremental',
                            return_value=[{'source': 'N1', 'target': 'N1', 'weight': 1.0}],
                        ):
                            with patch('graph.export_data.save_cache'):
                                with patch(
                                    'gzip.open', mock_open(read_data=json.dumps(test_notes))
                                ):
                                    main()


def test_export_data_incremental_public():
    test_notes = [{'guid': 'N1', 'deck': 'Deck A', 'flds': 'front\x1fback', 'mod': 123}]
    changes = {'Deck A': {'new_guids': {'N1'}, 'modified_guids': set(), 'removed_guids': set()}}

    with patch('sys.argv', ['export_data.py', '--public']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch(
                'graph.export_data.load_cache',
                return_value={'node_count': 1, 'link_count': 1, 'last_checksums': {}},
            ):
                with patch('graph.export_data.find_changed_notes', return_value=changes):
                    existing_data = json.dumps(
                        {
                            'nodes': [
                                {
                                    'id': 'N2',
                                    'deck': 'Deck A',
                                    'x': 1,
                                    'y': 2,
                                    'z': 3,
                                    'pagerank': 0.5,
                                }
                            ],
                            'links': [],
                        }
                    )
                    with patch('builtins.open', mock_open(read_data=existing_data)):
                        with patch(
                            'graph.references.find_references_incremental',
                            return_value=[{'source': 'N1', 'target': 'N1', 'weight': 1.0}],
                        ):
                            with patch('graph.export_data.save_cache'):
                                with patch(
                                    'gzip.open', mock_open(read_data=json.dumps(test_notes))
                                ):
                                    main()


class MockList(list):
    def __call__(self, data=False):
        if not data:
            return self
        else:
            return getattr(self, '_data', [])


def test_export_data_full_rebuild():
    test_notes = [{'guid': 'N1', 'deck': 'Deck A', 'flds': 'front\x1fback', 'mod': 123}]

    with patch('sys.argv', ['export_data.py', '--full']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch('builtins.open', mock_open()):
                with patch('graph.export_data.build_graph') as mock_build_graph:
                    mock_graph = MagicMock()

                    nodes_list = MockList(['N1'])
                    nodes_list._data = [
                        ('N1', {'front': 'front', 'deck': 'Deck A', 'pagerank': 0.5})
                    ]
                    mock_graph.nodes = nodes_list

                    edges_list = MockList([('N1', 'N1')])
                    edges_list._data = [('N1', 'N1', {'weight': 1.0})]
                    mock_graph.edges = edges_list

                    mock_build_graph.return_value = mock_graph

                    with patch(
                        'graph.export_data.compute_layout', return_value={'N1': (1.0, 2.0, 3.0)}
                    ):
                        with patch('graph.export_data.save_cache'):
                            with patch('gzip.open', mock_open(read_data=json.dumps(test_notes))):
                                main()


def test_export_data_full_rebuild_public():
    test_notes = [{'guid': 'N1', 'deck': 'Deck A', 'flds': 'front\x1fback', 'mod': 123}]

    with patch('sys.argv', ['export_data.py', '--full', '--public']):
        with patch('pathlib.Path.exists', return_value=True):
            with patch('builtins.open', mock_open()):
                with patch('graph.export_data.build_graph') as mock_build_graph:
                    mock_graph = MagicMock()

                    nodes_list = MockList(['N1'])
                    nodes_list._data = [
                        ('N1', {'front': 'front', 'deck': 'Deck A', 'pagerank': 0.5})
                    ]
                    mock_graph.nodes = nodes_list

                    edges_list = MockList([('N1', 'N1')])
                    edges_list._data = [('N1', 'N1', {'weight': 1.0})]
                    mock_graph.edges = edges_list

                    mock_build_graph.return_value = mock_graph

                    with patch(
                        'graph.export_data.compute_layout', return_value={'N1': (1.0, 2.0, 3.0)}
                    ):
                        with patch('graph.export_data.save_cache'):
                            with patch('gzip.open', mock_open(read_data=json.dumps(test_notes))):
                                main()


def test_find_changed_notes_sample_arg_mismatch():
    cache = {'version': 5, 'sample_arg': '2000', 'decks': {}}
    assert graph.export_data.find_changed_notes([], cache, sample_arg='all') is None
    cache_missing = {'version': 5, 'decks': {}}
    assert graph.export_data.find_changed_notes([], cache_missing, sample_arg='all') is None


def test_recompute_node_pageranks_per_deck_and_precision():
    nodes = [
        {'id': 'a1', 'deck': 'A', 'pagerank': 0.0, 'size': 0.5},
        {'id': 'a2', 'deck': 'A', 'pagerank': 0.0, 'size': 0.5},
        {'id': 'b1', 'deck': 'B', 'pagerank': 0.0, 'size': 0.5},
        {'id': 'b2', 'deck': 'B', 'pagerank': 0.0, 'size': 0.5},
    ]
    links = [
        {'source': 'a1', 'target': 'a2', 'weight': 1.0},
        {'source': 'b1', 'target': 'b2', 'weight': 1.0},
    ]
    graph.export_data._recompute_node_pageranks(nodes, links, is_public=False)

    assert abs(nodes[0]['pagerank'] + nodes[1]['pagerank'] - 1.0) < 1e-8
    assert abs(nodes[2]['pagerank'] + nodes[3]['pagerank'] - 1.0) < 1e-8
    assert nodes[1]['pagerank'] > nodes[0]['pagerank']


def test_recompute_node_pageranks_public_and_empty():
    graph.export_data._recompute_node_pageranks([], [], is_public=True)
    nodes = [
        {'id': 'a1', 'd': 'A', 'p': 0.0, 's': 0.5},
        {'id': 'a2', 'd': 'A', 'p': 0.0, 's': 0.5},
    ]
    links = [{'s': 'a1', 't': 'a2', 'w': 1.0}]
    graph.export_data._recompute_node_pageranks(nodes, links, is_public=True)
    assert abs(nodes[0]['p'] + nodes[1]['p'] - 1.0) < 1e-8
    assert nodes[1]['p'] > nodes[0]['p']


def test_save_cache_persists_sample_arg():
    m = mock_open()
    with patch('builtins.open', m):
        graph.export_data.save_cache(
            [{'guid': 'abc', 'deck': 'D1'}], 1, 0, output_file='out.json', sample_arg='all'
        )
    written = ''.join(call.args[0] for call in m().write.call_args_list)
    assert '"sample_arg": "all"' in written
    assert f'"version": {graph.export_data.CACHE_VERSION}' in written


def test_export_data_incremental_rebuilds_deck_on_df_shift_and_recomputes_pr():
    test_notes = [
        {'guid': f'N{i}', 'deck': 'Deck A', 'flds': f'word{i}\x1fback', 'mod': 1}
        for i in range(550)
    ]
    existing_nodes = [
        {
            'id': f'N{i}',
            'label': f'word{i}',
            'deck': 'Deck A',
            'pagerank': 0.000001,
            'size': 0.5,
            'x': 0,
            'y': 0,
            'z': 0,
        }
        for i in range(549)
    ]
    existing_data = json.dumps(
        {'nodes': existing_nodes, 'links': [{'source': 'N0', 'target': 'N1', 'weight': 1.0}]}
    )
    changes = {'Deck A': {'new_guids': {'N549'}, 'modified_guids': set(), 'removed_guids': set()}}
    cache = {
        'version': 5,
        'sample_arg': 'all',
        'decks': {'Deck A': {f'N{i}': 'fp' for i in range(549)}},
    }
    written_buf = []

    def fake_open(path, mode='r', *args, **kwargs):
        handle = mock_open(read_data=existing_data)()
        if 'w' in mode:
            handle.write.side_effect = written_buf.append
        return handle

    with (
        patch('sys.argv', ['export_data.py', 'all']),
        patch('pathlib.Path.exists', return_value=True),
        patch('graph.export_data.load_cache', return_value=cache),
        patch('graph.export_data.find_changed_notes', return_value=changes),
        patch('gzip.open', mock_open(read_data=json.dumps(test_notes))),
        patch('builtins.open', side_effect=fake_open),
        patch(
            'graph.references.find_references_for_deck_only',
            return_value=[{'source': 'N549', 'target': 'N0', 'weight': 2.0}],
        ) as mock_full_deck,
        patch('graph.export_data.save_cache'),
    ):
        main()

    mock_full_deck.assert_called_once()
    saved = json.loads(''.join(written_buf))
    by_id = {n['id']: n for n in saved['nodes']}
    assert abs(sum(n['pagerank'] for n in saved['nodes']) - 1.0) < 1e-6
    assert by_id['N0']['pagerank'] > by_id['N1']['pagerank']


def test_export_data_incremental_no_df_rebuild_below_floor():
    test_notes = [
        {'guid': f'N{i}', 'deck': 'Deck A', 'flds': f'word{i}\x1fback', 'mod': 1} for i in range(50)
    ]
    existing_nodes = [
        {
            'id': f'N{i}',
            'label': f'word{i}',
            'deck': 'Deck A',
            'pagerank': 0.01,
            'size': 1.0,
            'x': 0,
            'y': 0,
            'z': 0,
        }
        for i in range(49)
    ]
    existing_data = json.dumps({'nodes': existing_nodes, 'links': []})
    changes = {'Deck A': {'new_guids': {'N49'}, 'modified_guids': set(), 'removed_guids': set()}}
    cache = {
        'version': 5,
        'sample_arg': 'all',
        'decks': {'Deck A': {f'N{i}': 'fp' for i in range(49)}},
    }

    with (
        patch('sys.argv', ['export_data.py', 'all']),
        patch('pathlib.Path.exists', return_value=True),
        patch('graph.export_data.load_cache', return_value=cache),
        patch('graph.export_data.find_changed_notes', return_value=changes),
        patch('gzip.open', mock_open(read_data=json.dumps(test_notes))),
        patch('builtins.open', mock_open(read_data=existing_data)),
        patch('graph.references.find_references_for_deck_only') as mock_full_deck,
        patch('graph.references.find_references_incremental', return_value=[]) as mock_inc,
        patch('graph.export_data.save_cache'),
    ):
        main()

    mock_full_deck.assert_not_called()
    mock_inc.assert_called_once()


def test_export_data_public_never_writes_private_cache():
    test_notes = [{'guid': 'N1', 'deck': 'Deck A', 'flds': 'front\x1fback', 'mod': 123}]
    mock_graph = MagicMock()
    nodes_list = MockList(['N1'])
    nodes_list._data = [('N1', {'front': 'front', 'deck': 'Deck A', 'pagerank': 0.5})]
    mock_graph.nodes = nodes_list
    edges_list = MockList([])
    edges_list._data = []
    mock_graph.edges = edges_list

    with (
        patch('sys.argv', ['export_data.py', '--full', '--public']),
        patch('pathlib.Path.exists', return_value=True),
        patch('builtins.open', mock_open()),
        patch('graph.export_data.build_graph', return_value=mock_graph),
        patch('graph.export_data.compute_layout', return_value={'N1': (1.0, 2.0, 3.0)}),
        patch('graph.export_data.save_cache') as mock_save_cache,
        patch('gzip.open', mock_open(read_data=json.dumps(test_notes))),
    ):
        main()

    mock_save_cache.assert_not_called()
