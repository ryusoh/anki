"""
Tests for graph.references module.

Tests whole-front-field reference finding within decks (no cross-deck references).
"""

import pytest

from graph.references import find_references, find_references_for_deck


class TestFindReferences:
    """Test reference finding across all decks."""

    def test_find_references_english_deck(self):
        """Test finding references within English deck."""
        from graph.tests.fixtures import ENGLISH_NOTES

        edges = find_references(ENGLISH_NOTES)

        # eng001 front "flamboyant" appears in eng002 back
        # The code creates edges with source=text_owner (eng002) and target=pattern_owner (eng001)
        eng002_eng001 = [e for e in edges if e['source'] == 'eng002' and e['target'] == 'eng001']
        assert len(eng002_eng001) == 1
        assert eng002_eng001[0]['type'] == 'front_in_back'

        # eng005 front "style" appears in eng002 back ("A style of...")
        eng002_eng005 = [e for e in edges if e['source'] == 'eng002' and e['target'] == 'eng005']
        assert len(eng002_eng005) == 1

    def test_find_references_no_cross_deck(self):
        """Test that cross-deck references are NOT created."""
        from graph.tests.fixtures import ALL_NOTES

        edges = find_references(ALL_NOTES)

        english_guids = {'eng001', 'eng002', 'eng003', 'eng004', 'eng005'}
        calculus_guids = {'calc001', 'calc002', 'calc003'}
        biology_guids = {'bio001', 'bio002'}

        for edge in edges:
            source = edge['source']
            target = edge['target']

            if source in english_guids:
                assert target in english_guids, f"Cross-deck edge: {source} -> {target}"
            elif source in calculus_guids:
                assert target in calculus_guids, f"Cross-deck edge: {source} -> {target}"
            elif source in biology_guids:
                assert target in biology_guids, f"Cross-deck edge: {source} -> {target}"

    def test_find_references_calculus_deck(self):
        """Test finding references within Calculus deck."""
        from graph.tests.fixtures import CALCULUS_NOTES

        edges = find_references(CALCULUS_NOTES)

        # calc001 front "derivative" appears in calc002 back
        calc002_calc001 = [
            e for e in edges if e['source'] == 'calc002' and e['target'] == 'calc001'
        ]
        assert len(calc002_calc001) == 1
        assert calc002_calc001[0]['type'] == 'front_in_back'

    def test_find_references_biology_deck(self):
        """Test finding references within Biology deck."""
        from graph.tests.fixtures import BIOLOGY_NOTES

        edges = find_references(BIOLOGY_NOTES)

        # bio001 front "mitochondria" appears in bio002 back
        bio002_bio001 = [e for e in edges if e['source'] == 'bio002' and e['target'] == 'bio001']
        assert len(bio002_bio001) == 1

        # bio002 front "atp" appears in bio001 back ("produces ATP")
        bio001_bio002 = [e for e in edges if e['source'] == 'bio001' and e['target'] == 'bio002']
        assert len(bio001_bio002) == 1

    def test_find_references_empty(self):
        """Test finding references in empty list."""
        edges = find_references([])
        assert edges == []

    def test_find_references_single_note(self):
        """Test finding references with single note (no edges possible)."""
        from graph.tests.fixtures import ENGLISH_NOTES

        edges = find_references([ENGLISH_NOTES[0]])
        assert edges == []

    def test_edge_has_correct_type(self):
        """Test that edges have correct type field."""
        from graph.tests.fixtures import ENGLISH_NOTES

        edges = find_references(ENGLISH_NOTES)

        for edge in edges:
            assert 'type' in edge
            assert edge['type'] in ['front_in_front', 'front_in_back']
            assert 'source' in edge
            assert 'target' in edge

    def test_no_self_references(self):
        """Test that no card references itself."""
        from graph.tests.fixtures import ALL_NOTES

        edges = find_references(ALL_NOTES)

        for edge in edges:
            assert edge['source'] != edge['target']

    def test_front_in_front_detection(self):
        """Test detection when one card's front appears in another card's front."""
        notes = [
            {'guid': 'a', 'deck': 'Test', 'flds': 'sine::trig function', 'tags': ''},
            {
                'guid': 'b',
                'deck': 'Test',
                'flds': 'sine wave::oscillation pattern of sine',
                'tags': '',
            },
        ]
        edges = find_references(notes)

        b_to_a = [e for e in edges if e['source'] == 'b' and e['target'] == 'a']
        assert len(b_to_a) == 1
        assert b_to_a[0]['type'] == 'front_in_front'

    def test_short_fronts_ignored(self):
        """Test that very short front fields (< 2 chars) don't create edges."""
        notes = [
            {'guid': 'a', 'deck': 'Test', 'flds': 'x::variable', 'tags': ''},
            {'guid': 'b', 'deck': 'Test', 'flds': 'f(x)::function of x', 'tags': ''},
        ]
        edges = find_references(notes)
        targeting_a = [e for e in edges if e['target'] == 'a']
        assert len(targeting_a) == 0


class TestFindReferencesForDeck:
    """Test per-deck reference finding."""

    def test_find_references_for_deck(self):
        """Test finding references for specific deck."""
        from graph.tests.fixtures import ALL_NOTES

        edges = find_references_for_deck(ALL_NOTES, 'English Vocabulary')

        english_guids = {'eng001', 'eng002', 'eng003', 'eng004', 'eng005'}

        for edge in edges:
            assert edge['source'] in english_guids
            assert edge['target'] in english_guids

    def test_find_references_for_deck_nonexistent(self):
        """Test finding references for nonexistent deck."""
        from graph.tests.fixtures import ALL_NOTES

        edges = find_references_for_deck(ALL_NOTES, 'Nonexistent Deck')
        assert edges == []


class TestReferenceWeights:
    """Test edge weight calculation."""

    def test_edge_has_weight(self):
        """Test that edges have weight field."""
        from graph.tests.fixtures import ENGLISH_NOTES

        edges = find_references(ENGLISH_NOTES)

        for edge in edges:
            assert 'weight' in edge
            assert isinstance(edge['weight'], (int, float))
            assert edge['weight'] > 0

    def test_front_in_front_weighs_more(self):
        """Test that front-in-front edges weigh more than front-in-back."""
        from graph.references import EDGE_WEIGHTS

        assert EDGE_WEIGHTS['front_in_front'] > EDGE_WEIGHTS['front_in_back']


def test_get_pool():
    from unittest.mock import MagicMock, patch

    from graph.references import _get_pool

    with patch('multiprocessing.get_context') as mock_get_context:
        mock_ctx = MagicMock()
        mock_get_context.return_value = mock_ctx
        mock_pool = MagicMock()
        mock_ctx.Pool.return_value = mock_pool

        result = _get_pool(4)
        mock_get_context.assert_called_with("fork")
        mock_ctx.Pool.assert_called_with(4)
        assert result == mock_pool


def test_edge_type():
    from graph.references import _edge_type

    assert _edge_type(True, False) == "front_in_front"
    assert _edge_type(False, False) == "front_in_back"
    assert _edge_type(True, True) == "subphrase_in_front"
    assert _edge_type(False, True) == "subphrase_in_back"


def test_normalize():
    from graph.references import _normalize

    assert _normalize("Test ") == "test"
    assert _normalize("Test (abc)") == "test (abc)"
    assert _normalize("Test [abc]") == "test [abc]"
    assert _normalize("") == ""


def test_build_automaton_empty():
    import pytest

    from graph.references import _build_automaton

    try:
        import ahocorasick
    except ImportError:
        pytest.skip("ahocorasick not available")

    automaton, guids = _build_automaton([])
    assert len(automaton) == 0
    assert len(guids) == 0


def test_build_automaton_with_data():
    import pytest

    from graph.references import _build_automaton

    try:
        import ahocorasick
    except ImportError:
        pytest.skip("ahocorasick not available")

    notes = [
        {
            'guid': '1',
            'front': 'hello',
            'front_len': 5,
            'subphrases': ['hi'],
            'match_front': True,
        }
    ]
    automaton, guids = _build_automaton(notes)
    assert len(automaton) == 2
    assert 'hello' in guids
    assert 'hi' in guids
    assert guids['hello'] == [('1', False)]
    assert guids['hi'] == [('1', True)]


def test_apply_df_filter_empty():
    from graph.references import _apply_df_filter

    notes = []
    _apply_df_filter(notes, {})
    assert notes == []


def test_apply_df_filter_with_data():
    from graph.references import _apply_df_filter

    notes_large = [{'front': 'front', 'subphrases_raw': []} for _ in range(50)]
    notes_large[0]['subphrases_raw'] = ['rare', 'common']

    df = {'rare': 1, 'common': 50, 'front': 1}
    _apply_df_filter(notes_large, df)
    assert 'rare' in notes_large[0]['subphrases']
    assert 'common' not in notes_large[0]['subphrases']
    assert notes_large[0]['match_front'] is True


def test_scan_chunk_single_match():
    import pytest

    from graph.references import _scan_chunk

    try:
        import ahocorasick
    except ImportError:
        pytest.skip("ahocorasick not available")

    all_note_fields = [
        {
            'guid': '1',
            'front': 'hello',
            'front_len': 5,
            'subphrases': [],
            'match_front': True,
        }
    ]
    chunk = [{'guid': '2', 'front': 'hello world', 'other': ''}]

    result = _scan_chunk((chunk, all_note_fields, 'deck'))
    assert len(result) == 1
    assert result[0]['source'] == '2'
    assert result[0]['target'] == '1'
    assert result[0]['type'] == 'front_in_front'
    assert result[0]['deck'] == 'deck'


def test_find_refs_bruteforce():
    from graph.references import _find_refs_bruteforce

    notes = [
        {
            'guid': '1',
            'front': 'hello',
            'front_norm': 'hello',
            'front_len': 5,
            'subphrases': [],
            'other': '',
            'other_norm': '',
            'match_front': True,
        },
        {
            'guid': '2',
            'front': 'world hello',
            'front_norm': 'hello world',
            'front_len': 11,
            'subphrases': [],
            'other': 'hello test',
            'other_norm': '',
            'match_front': True,
        },
    ]

    edges = _find_refs_bruteforce(notes, "deck")
    assert len(edges) >= 1

    def test_normalize(self):
        from graph.references import _normalize

        assert _normalize("A B C") == "a b c"
        assert _normalize("A_B-C") == "a_b-c"
        assert _normalize("A, B! C?") == "a, b! c?"
        assert _normalize("") == ""

    def test_tokenize_front(self):
        from graph.references import _tokenize_front

        tokens = _tokenize_front("hello:world:hello")
        assert set(tokens) == {"hello", "world"}

        tokens2 = _tokenize_front("hi/there")
        assert set(tokens2) == {"hi", "there"}

    def test_edge_type(self):
        from graph.references import _edge_type

        assert _edge_type(True, False) == "front_in_front"
        assert _edge_type(False, False) == "front_in_back"
        assert _edge_type(True, True) == "subphrase_in_front"
        assert _edge_type(False, True) == "subphrase_in_back"

    def test_compute_df(self):
        from graph.references import _compute_df

        note_fields = [
            {'front': 'cat', 'other': 'dog rat', 'front_len': 3, 'subphrases_raw': ['cat', 'dog']},
            {
                'front': 'bat',
                'other': 'cat cat dog',
                'front_len': 3,
                'subphrases_raw': ['cat', 'bat'],
            },
        ]
        df = _compute_df(note_fields)
        assert df['cat'] == 2
        assert df['dog'] == 2
        assert df['bat'] == 1

    def test_prepare_note_fields(self):
        from graph.references import _prepare_note_fields

        notes = [{'guid': '1', 'flds': 'Cat\x1fDog'}]
        res = _prepare_note_fields(notes, "Deck")
        assert len(res) == 1
        assert res[0]['guid'] == '1'
        assert res[0]['front'] == 'cat'
        assert res[0]['other'] == 'dog'

    def test_apply_df_filter(self):
        from graph.references import _apply_df_filter

        notes = [
            {'guid': str(i), 'subphrases_raw': ['common', 'rare'], 'front': 'xyz'}
            for i in range(100)
        ]
        notes[0]['front'] = 'common'
        notes[1]['front'] = 'rare'
        df = {'common': 60, 'rare': 1, 'xyz': 1}
        _apply_df_filter(notes, df)
        assert notes[0]['subphrases'] == ['rare']


import sys
from unittest.mock import MagicMock, patch

import pytest

import graph.references
from graph.references import (
    HAS_AHO,
    _find_refs_aho,
    _find_refs_aho_parallel,
    _find_refs_bruteforce,
    _scan_chunk,
    _scan_target,
    find_references_incremental,
)
from graph.tests.fixtures import ENGLISH_NOTES


class MockAutomaton:
    def __init__(self):
        self.words = {}

    def add_word(self, word, value):
        self.words[word] = value

    def make_automaton(self):
        pass

    def iter(self, string):
        for word, value in self.words.items():
            pos = string.find(word)
            while pos != -1:
                yield (pos + len(word) - 1, value)
                pos = string.find(word, pos + 1)

    def __len__(self):
        return len(self.words)


@pytest.fixture(autouse=True)
def mock_ahocorasick():
    prev_sys_mod = sys.modules.get('ahocorasick')
    has_attr = hasattr(graph.references, 'ahocorasick')
    prev_ref_attr = getattr(graph.references, 'ahocorasick', None)
    prev_has_aho = graph.references.HAS_AHO

    mock_aho = MagicMock()
    mock_aho.Automaton = MockAutomaton
    sys.modules['ahocorasick'] = mock_aho
    graph.references.ahocorasick = mock_aho
    graph.references.HAS_AHO = True
    yield

    if prev_sys_mod is None:
        sys.modules.pop('ahocorasick', None)
    else:
        sys.modules['ahocorasick'] = prev_sys_mod
    if has_attr:
        graph.references.ahocorasick = prev_ref_attr
    elif hasattr(graph.references, 'ahocorasick'):
        delattr(graph.references, 'ahocorasick')
    graph.references.HAS_AHO = prev_has_aho


def test_find_refs_aho():
    from graph.references import _apply_df_filter, _compute_df, _prepare_note_fields

    fields = _prepare_note_fields(ENGLISH_NOTES)
    df = _compute_df(fields)
    _apply_df_filter(fields, df)

    edges = _find_refs_aho(fields, 'English')
    assert isinstance(edges, list)
    assert _find_refs_aho([], 'English') == []


def test_find_refs_aho_parallel():
    from graph.references import _apply_df_filter, _compute_df, _prepare_note_fields

    fields = _prepare_note_fields(ENGLISH_NOTES)
    df = _compute_df(fields)
    _apply_df_filter(fields, df)

    with patch('graph.references._get_pool') as mock_pool:
        mock_pool_instance = MagicMock()
        mock_pool.return_value.__enter__.return_value = mock_pool_instance

        def mock_map(func, chunks):
            return [func(chunk) for chunk in chunks]

        mock_pool_instance.map = mock_map
        edges = _find_refs_aho_parallel(fields, 'English')
        assert isinstance(edges, list)


def test_find_references_incremental():
    edges = find_references_incremental(ENGLISH_NOTES, {'eng001'}, 'English')
    assert isinstance(edges, list)

    edges_empty = find_references_incremental(ENGLISH_NOTES, set(), 'English')
    assert edges_empty == []


def test_scan_target():
    tgt = {'guid': 't1', 'front': 'hello world', 'other': 'other text'}
    automaton = MockAutomaton()
    automaton.add_word('hello', 'hello')
    automaton.add_word('other', 'other')
    guid_by_pattern = {
        'hello': [('s1', False), ('t1', False)],
        'other': [('s2', True), ('t1', False)],
    }
    edges = []
    seen_edges = set()
    _scan_target(tgt, automaton, guid_by_pattern, 'Deck', edges, seen_edges)
    assert len(edges) > 0


def test_find_refs_bruteforce_edges():
    from graph.references import _prepare_note_fields

    fields = [
        {'guid': 'short', 'front': 'hi', 'front_len': 2, 'other': '', 'subphrases': []},
        {
            'guid': 'nopat',
            'front': 'hello',
            'front_len': 5,
            'other': '',
            'subphrases': [],
            'match_front': False,
        },
        {
            'guid': 'valid1',
            'front': 'pattern',
            'front_len': 7,
            'other': 'test',
            'subphrases': ['pattern_sub'],
            'match_front': True,
        },
        {
            'guid': 'valid2',
            'front': 'something',
            'front_len': 9,
            'other': 'pattern',
            'subphrases': [],
            'match_front': True,
        },
        {
            'guid': 'valid3',
            'front': 'pattern',
            'front_len': 7,
            'other': '',
            'subphrases': [],
            'match_front': True,
        },
    ]
    edges = _find_refs_bruteforce(fields, 'English')
    assert isinstance(edges, list)
    assert _find_refs_bruteforce([], 'English') == []


def test_aho_short_and_no_patterns():
    from graph.references import _prepare_note_fields

    fields = [
        {'guid': 'short', 'front': 'hi', 'front_len': 2, 'other': '', 'subphrases': []},
        {
            'guid': 'nopat',
            'front': 'hello',
            'front_len': 5,
            'other': '',
            'subphrases': [],
            'match_front': False,
        },
        {
            'guid': 'valid1',
            'front': 'pattern',
            'front_len': 7,
            'other': '',
            'subphrases': ['pattern_sub'],
            'match_front': True,
        },
        {
            'guid': 'valid2',
            'front': 'pattern',
            'front_len': 7,
            'other': '',
            'subphrases': ['pattern_sub'],
            'match_front': True,
        },
    ]
    edges = _find_refs_aho(fields, 'English')
    assert isinstance(edges, list)


def test_scan_chunk():
    from graph.references import _prepare_note_fields

    fields = [
        {
            'guid': 't1',
            'front': 'hello world',
            'front_len': 11,
            'other': 'other text',
            'subphrases': [],
            'match_front': True,
        },
        {
            'guid': 's1',
            'front': 'hello',
            'front_len': 5,
            'other': '',
            'subphrases': [],
            'match_front': True,
        },
        {
            'guid': 's2',
            'front': 'other',
            'front_len': 5,
            'other': '',
            'subphrases': [],
            'match_front': True,
        },
    ]
    chunk = [fields[0]]
    args = (chunk, fields, 'Deck')
    edges = _scan_chunk(args)
    assert len(edges) > 0

    args_empty = (chunk, [], 'Deck')
    assert _scan_chunk(args_empty) == []


def test_compute_df_empty():
    from graph.references import _compute_df

    assert _compute_df([]) == {}


def test_compute_df_no_tokens():
    from graph.references import _compute_df

    notes = [{'front_len': 0, 'front': '', 'subphrases_raw': set()}]
    assert _compute_df(notes) == {}


def test_compute_df_with_ahocorasick():
    from graph.references import HAS_AHO, _compute_df

    # Force ahocorasick block execution if possible, fallback to regex block if not available
    notes = [
        {'front_len': 5, 'front': f'word{i}', 'subphrases_raw': set(), 'other': f'has word{i}'}
        for i in range(25)
    ]
    if HAS_AHO:
        df = _compute_df(notes)
        assert len(df) == 25
        assert df['word0'] == 1


def test_find_references_empty():
    from graph.references import find_references

    assert find_references([]) == []


def test_find_references_progress():
    from unittest.mock import MagicMock, patch

    from graph.references import find_references

    notes = [{'guid': '1', 'deck': 'A', 'flds': 'front\x1fback'}]
    progress_mock = MagicMock()
    with patch('graph.references.find_references_for_deck_only', return_value=['edge']):
        res = find_references(notes, progress_callback=progress_mock)
        assert res == ['edge']
        progress_mock.assert_called_once_with('A', 0, 1, 1)


def test_word_boundary_blocks_mid_word_latin_matches():
    notes = [
        {'guid': 'gator', 'deck': 'English', 'flds': 'gator::alligator short', 'tags': ''},
        {'guid': 'nav', 'deck': 'English', 'flds': 'navigator::one who navigates', 'tags': ''},
        {'guid': 'der', 'deck': 'English', 'flds': 'derogatory::showing disrespect', 'tags': ''},
        {
            'guid': 'seen',
            'deck': 'English',
            'flds': 'spotted::saw a gator in the river',
            'tags': '',
        },
    ]
    edges = find_references(notes)
    pairs = {(e['source'], e['target']) for e in edges}
    assert ('nav', 'gator') not in pairs
    assert ('der', 'gator') not in pairs
    assert ('seen', 'gator') in pairs


def test_example_feedback_edge_dropped_for_word_and_sentence():
    notes = [
        {
            'guid': 'word',
            'deck': '言語\x1f日語',
            'flds': 'あなた::この本、あなたにあげます。',
            'tags': '',
        },
        {
            'guid': 'sent',
            'deck': '言語\x1f日語',
            'flds': 'この本、あなたにあげます。::I will give you this book.',
            'tags': '',
        },
    ]
    edges = find_references(notes)
    pairs = {(e['source'], e['target']): e['type'] for e in edges}
    assert pairs.get(('sent', 'word')) == 'front_in_front'
    assert ('word', 'sent') not in pairs


def test_cjk_stop_subphrases_and_japanese_punctuation_filtered():
    from graph.references import _prepare_note_fields

    notes = [
        {'guid': 'jp1', 'flds': '名刺（お渡し）します。::business card', 'tags': ''},
    ]
    fields = _prepare_note_fields(notes, '言語\x1f日語')
    raw = fields[0]['subphrases_raw']
    assert '名刺' in raw
    assert 'します' not in raw
    assert 'します。' not in raw


def test_find_references_incremental_passes_deck_name():
    notes = [
        {'guid': 'jp1', 'flds': '名刺（ab）します。::business card', 'tags': ''},
        {'guid': 'jp2', 'flds': '他のカード::ab します。', 'tags': ''},
    ]
    with patch(
        'graph.references._prepare_note_fields', wraps=graph.references._prepare_note_fields
    ) as spy:
        find_references_incremental(notes, {'jp1'}, '言語\x1f日語')
    spy.assert_called_once_with(notes, '言語\x1f日語')


def test_english_parenthetical_stripped_but_non_english_kept():
    en_notes = [
        {'guid': 'hooch', 'deck': '言語\x1f英語', 'flds': 'hooch (house)::liquor', 'tags': ''},
        {
            'guid': 'big',
            'deck': '言語\x1f英語',
            'flds': 'mansion::big house on the hill',
            'tags': '',
        },
    ]
    assert find_references(en_notes) == []

    fin_notes = [
        {'guid': 'grp', 'deck': '金融', 'flds': '群 (group)::algebraic structure', 'tags': ''},
        {'guid': 'ab', 'deck': '金融', 'flds': 'abelian::abelian group', 'tags': ''},
    ]
    pairs = {(e['source'], e['target']) for e in find_references(fin_notes)}
    assert ('ab', 'grp') in pairs


def test_no_split_on_hyphen_apostrophe_or_comma_and_max_subphrase_cap():
    notes = [
        {'guid': 'hyph', 'deck': '言語\x1f英語', 'flds': 'house-to-house::combat', 'tags': ''},
        {'guid': 'apos', 'deck': '言語\x1f英語', 'flds': "men's room::restroom", 'tags': ''},
        {'guid': 'big', 'deck': '言語\x1f英語', 'flds': 'big house::three men walked', 'tags': ''},
    ]
    assert find_references(notes) == []

    wu_list = [
        {
            'guid': 'list',
            'deck': '言語\x1f呉語',
            'flds': '亲属：太太，老爹，亲娘，阿爷::family',
            'tags': '',
        },
        {'guid': 'wife', 'deck': '言語\x1f呉語', 'flds': '太太::wife', 'tags': ''},
    ]
    wu_pairs = {(e['source'], e['target']) for e in find_references(wu_list)}
    assert ('list', 'wife') in wu_pairs
    assert ('wife', 'list') not in wu_pairs

    from graph.references import _tokenize_front

    assert _tokenize_front('a1:b2:c3:d4') == set()


def test_full_front_ownership_prevents_subphrase_hijack():
    notes = [
        {'guid': 'you', 'deck': '言語\x1f日語', 'flds': 'あなた::you', 'tags': ''},
        {
            'guid': 'sent',
            'deck': '言語\x1f日語',
            'flds': '日本は一夫多妻制ではないんですよ：あなた::ex',
            'tags': '',
        },
        {'guid': 'like', 'deck': '言語\x1f日語', 'flds': 'あなたが好き::i like you', 'tags': ''},
    ]
    pairs = {(e['source'], e['target']) for e in find_references(notes)}
    assert ('like', 'you') in pairs
    assert ('like', 'sent') not in pairs


def test_unicode_word_boundary_blocks_accented_mid_word_match():
    notes = [
        {'guid': 'cafe', 'deck': '言語\x1f英語', 'flds': 'café::coffee shop', 'tags': ''},
        {'guid': 'bad', 'deck': '言語\x1f英語', 'flds': 'decaféinated::no caffeine', 'tags': ''},
        {'guid': 'ok', 'deck': '言語\x1f英語', 'flds': 'meet::at the café.', 'tags': ''},
    ]
    pairs = {(e['source'], e['target']) for e in find_references(notes)}
    assert ('bad', 'cafe') not in pairs
    assert ('ok', 'cafe') in pairs


def test_scan_target_prefers_higher_weight_front_in_front_over_subphrase():
    tgt = {'guid': 't1', 'front': 'alpha (beta) test', 'other': ''}
    automaton = MockAutomaton()
    automaton.add_word('alpha', 'alpha')
    automaton.add_word('alpha (beta)', 'alpha (beta)')
    guid_by_pattern = {
        'alpha': [('s1', True)],
        'alpha (beta)': [('s1', False)],
    }
    edges = []
    _scan_target(tgt, automaton, guid_by_pattern, 'Deck', edges)
    assert len(edges) == 1
    assert edges[0]['type'] == 'front_in_front'
    assert edges[0]['weight'] == 3.0


def test_scan_target_respects_existing_seen_edges_and_all_occurrences():
    tgt = {'guid': 't1', 'front': 'navigator saw a gator', 'other': ''}
    automaton = MockAutomaton()
    automaton.add_word('gator', 'gator')
    guid_by_pattern = {'gator': [('s1', False)]}
    edges = []
    seen = set()
    _scan_target(tgt, automaton, guid_by_pattern, 'Deck', edges, seen)
    assert len(edges) == 1
    assert ('t1', 's1') in seen
    # Second call with same seen set skips duplicate
    _scan_target(tgt, automaton, guid_by_pattern, 'Deck', edges, seen)
    assert len(edges) == 1


def test_subphrase_in_back_feedback_edge_dropped():
    from graph.references import _drop_example_feedback_edges

    # Directly verify subphrase_in_back -> reverse front_in_front is dropped when B is longer.
    edges = [
        {
            'source': 'sent',
            'target': 'word',
            'type': 'front_in_front',
            'weight': 3.0,
            'deck': '言語\x1f台語',
        },
        {
            'source': 'word',
            'target': 'sent',
            'type': 'subphrase_in_back',
            'weight': 1.0,
            'deck': '言語\x1f台語',
        },
    ]
    kept = _drop_example_feedback_edges(edges, {'word': 2, 'sent': 5})
    assert [(e['source'], e['target']) for e in kept] == [('sent', 'word')]

    # And front_in_back -> reverse subphrase_in_front is dropped when B is longer.
    notes = [
        {'guid': 'word', 'deck': '言語\x1f台語', 'flds': '這馬::這馬幾點？', 'tags': ''},
        {
            'guid': 'sent',
            'deck': '言語\x1f台語',
            'flds': '這馬幾點？::what time is it now?',
            'tags': '',
        },
    ]
    found = find_references(notes)
    pairs = {(e['source'], e['target']): e['type'] for e in found}
    assert pairs.get(('sent', 'word')) in ('front_in_front', 'subphrase_in_front')
    assert ('word', 'sent') not in pairs


def test_max_allowed_df_floor_and_scaling():
    from graph.references import max_allowed_df

    assert max_allowed_df(0) == 10
    assert max_allowed_df(549) == 10
    assert max_allowed_df(550) == 11
    assert max_allowed_df(50000) == 1000


def test_find_references_incremental_no_aho_filters_to_changed_guids():
    notes = [
        {'guid': 'a', 'deck': 'English', 'flds': 'alpha::alpha beta', 'tags': ''},
        {'guid': 'b', 'deck': 'English', 'flds': 'beta::alpha beta', 'tags': ''},
        {'guid': 'c', 'deck': 'English', 'flds': 'gamma::gamma only', 'tags': ''},
    ]
    orig = graph.references.HAS_AHO
    graph.references.HAS_AHO = False
    try:
        edges = find_references_incremental(notes, {'c'}, 'English')
    finally:
        graph.references.HAS_AHO = orig
    assert edges == []

    graph.references.HAS_AHO = False
    try:
        edges_a = find_references_incremental(notes, {'a'}, 'English')
    finally:
        graph.references.HAS_AHO = orig
    assert edges_a
    assert all(e['source'] == 'a' or e['target'] == 'a' for e in edges_a)
