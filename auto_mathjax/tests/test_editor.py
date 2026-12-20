from unittest.mock import MagicMock, patch

from auto_mathjax import _apply_mathjax, on_editor_did_init_buttons


def test_apply_mathjax_none_note_or_field():
    editor = MagicMock()
    editor.note = None
    editor.currentField = 0
    _apply_mathjax(editor)

    editor.note = MagicMock()
    editor.currentField = None
    _apply_mathjax(editor)


def test_apply_mathjax_invalid_field_idx():
    editor = MagicMock()
    editor.note.fields = ["Test"]
    editor.currentField = -1
    _apply_mathjax(editor)

    editor.currentField = 1
    _apply_mathjax(editor)


def test_apply_mathjax_no_changes():
    editor = MagicMock()
    editor.note.fields = ["No math here"]
    editor.currentField = 0
    _apply_mathjax(editor)

    editor.note.flush.assert_not_called()
    editor.loadNoteKeepingFocus.assert_not_called()


def test_apply_mathjax_no_changes_shows_tooltip():
    """A no-op press must say so and name the focused field — silent no-ops
    made wrong-field focus undiagnosable."""
    editor = MagicMock()
    editor.note.fields = ["No math here"]
    editor.currentField = 0
    with patch("auto_mathjax.tooltip") as mock_tooltip:
        _apply_mathjax(editor)
    mock_tooltip.assert_called_once()
    assert "field 1" in mock_tooltip.call_args[0][0]


def test_apply_mathjax_conversion_shows_tooltip():
    """A successful conversion confirms with a tooltip."""
    editor = MagicMock()
    editor.note.fields = ["$math$"]
    editor.currentField = 0
    editor.addMode = True
    with patch("auto_mathjax.tooltip") as mock_tooltip:
        _apply_mathjax(editor)
    mock_tooltip.assert_called_once()


def test_apply_mathjax_flush_exception():
    editor = MagicMock()
    editor.note.fields = ["$math$"]
    editor.currentField = 0
    editor.addMode = False
    editor.note.flush.side_effect = Exception("flush error")

    _apply_mathjax(editor)

    assert editor.note.fields[0] == r"\(math\)"
    editor.loadNoteKeepingFocus.assert_called_once()


def test_apply_mathjax_load_exception():
    editor = MagicMock()
    editor.note.fields = ["$math$"]
    editor.currentField = 0
    editor.addMode = False
    editor.loadNoteKeepingFocus.side_effect = Exception("load error")

    _apply_mathjax(editor)

    assert editor.note.fields[0] == r"\(math\)"
    editor.note.flush.assert_called_once()


def test_apply_mathjax_add_mode_skip_flush():
    editor = MagicMock()
    editor.note.fields = ["$math$"]
    editor.currentField = 0
    editor.addMode = True

    _apply_mathjax(editor)

    editor.note.flush.assert_not_called()
    editor.loadNoteKeepingFocus.assert_called_once()


def test_on_editor_did_init_buttons():
    editor = MagicMock()
    editor.addButton.return_value = "button"
    buttons = []

    on_editor_did_init_buttons(buttons, editor)

    editor.addButton.assert_called_once()
    assert buttons == ["button"]
