import os
from unittest.mock import MagicMock, patch

import auto_wiktionary
from auto_wiktionary import (
    _apply_wiktionary,
    _on_selection_result,
    _use_front_field,
    on_auto_wiktionary,
    on_editor_did_init_buttons,
)


def test_apply_wiktionary_no_text():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.clean_html_text", return_value=""),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "")
    assert mock_tooltip.called


def test_apply_wiktionary_no_back_field():
    editor = MagicMock()
    editor.note = MagicMock()
    editor.note.keys.return_value = ["front"]
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="html"),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="parsed"),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "test")
    assert mock_tooltip.called


def test_apply_wiktionary_success():
    editor = MagicMock()
    editor.note = MagicMock()
    editor.note.keys.return_value = ["Front", "Back"]
    editor.note.fields = ["", ""]
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="html"),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="parsed_html"),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "test")
    assert "parsed_html" in editor.note.fields[1]
    assert editor.loadNoteKeepingFocus.called
    assert mock_tooltip.called


def test_on_auto_wiktionary_no_note():
    editor = MagicMock()
    editor.note = None
    on_auto_wiktionary(editor)
    assert not editor.web.evalWithCallback.called


def test_on_auto_wiktionary_with_note():
    editor = MagicMock()
    editor.note = MagicMock()
    on_auto_wiktionary(editor)
    assert editor.web.evalWithCallback.called


def test_on_selection_result_with_selection():
    editor = MagicMock()
    _on_selection_result(editor, "selected text")
    assert editor.saveNow.called


def test_on_selection_result_no_selection():
    editor = MagicMock()
    _on_selection_result(editor, "")
    assert editor.saveNow.called


def test_use_front_field_no_note():
    editor = MagicMock()
    editor.note = None
    _use_front_field(editor)
    # Shouldn't raise


def test_use_front_field_no_front_field():
    editor = MagicMock()
    editor.note = MagicMock()
    editor.note.keys.return_value = ["NotFront"]
    with patch("auto_wiktionary.tooltip") as mock_tooltip:
        _use_front_field(editor)
    assert mock_tooltip.called


def test_use_front_field_success():
    editor = MagicMock()
    editor.note = MagicMock()
    editor.note.keys.return_value = ["Front"]
    editor.note.fields = ["front text"]
    with patch("auto_wiktionary._apply_wiktionary") as mock_apply:
        _use_front_field(editor)
        mock_apply.assert_called_with(editor, "front text")


def test_on_editor_did_init_buttons():
    editor = MagicMock()
    on_editor_did_init_buttons([], editor)
    assert editor.addButton.called


def test_apply_wiktionary_unsupported_language():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="unsupported"),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "test")
    assert mock_tooltip.called


def test_apply_wiktionary_no_html_found():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value=""),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "test")
    assert mock_tooltip.called


def test_apply_wiktionary_parse_failure():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="html"),
        patch("auto_wiktionary.parse_wiktionary_html", return_value=""),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "test")
    assert mock_tooltip.called


def test_apply_wiktionary_exception():
    editor = MagicMock()
    editor.note = MagicMock()
    editor.note.keys.return_value = ["Front", "Back"]
    editor.note.fields = ["", ""]
    editor.loadNoteKeepingFocus.side_effect = Exception("test error")
    with (
        patch("auto_wiktionary.clean_html_text", return_value="test"),
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="html"),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="parsed_html"),
    ):
        _apply_wiktionary(editor, "test")
    # Coverage should handle the exception catch block silently


def test_apply_wiktionary_no_candidates():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.detect_language", return_value="en"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value=""),
        patch("auto_wiktionary.get_wiktionary_candidates", return_value=[]),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "not_found")
        mock_tooltip.assert_called_with(
            "Word 'not_found' not found in en.wiktionary and no suggestions found."
        )


def test_apply_wiktionary_redirect_fetch_fails():
    editor = MagicMock()
    with (
        patch("auto_wiktionary.detect_language", return_value="ja"),
        patch(
            "auto_wiktionary.fetch_wiktionary_html", side_effect=["redirect_html", "Error: failed"]
        ),
        patch("auto_wiktionary.detect_kanji_redirect", return_value=("reading", ["reading"])),
        patch("auto_wiktionary.tooltip") as mock_tooltip,
    ):
        _apply_wiktionary(editor, "kanji")
        mock_tooltip.assert_called_with("Could not fetch redirected reading 'reading'.")


def test_apply_wiktionary_redirect_success_with_readings():
    editor = MagicMock()
    editor.note.keys.return_value = ["Front", "Back"]
    editor.note.fields = ["Kanji", ""]
    editor.addMode = False

    with (
        patch("auto_wiktionary.detect_language", return_value="ja"),
        patch("auto_wiktionary.fetch_wiktionary_html", side_effect=["redirect_html", "valid_html"]),
        patch("auto_wiktionary.detect_kanji_redirect", return_value=("reading", ["reading"])),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="<p>def</p>"),
        patch("auto_wiktionary.inject_redirect_pronunciation", return_value="<p>def injected</p>"),
    ):
        _apply_wiktionary(editor, "kanji")

    assert "def injected" in editor.note.fields[1]


def test_apply_wiktionary_none_note_post_fetch():
    editor = MagicMock()
    editor.note = None
    with (
        patch("auto_wiktionary.detect_language", return_value="ja"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="valid_html"),
        patch("auto_wiktionary.detect_kanji_redirect", return_value=None),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="<p>def</p>"),
    ):
        _apply_wiktionary(editor, "word")


def test_apply_wiktionary_flush_exception():
    editor = MagicMock()
    editor.note.keys.return_value = ["Front", "Back"]
    editor.note.fields = ["Kanji", ""]
    editor.addMode = False
    editor.note.flush.side_effect = Exception("flush error")

    with (
        patch("auto_wiktionary.detect_language", return_value="ja"),
        patch("auto_wiktionary.fetch_wiktionary_html", return_value="valid_html"),
        patch("auto_wiktionary.detect_kanji_redirect", return_value=None),
        patch("auto_wiktionary.parse_wiktionary_html", return_value="<p>def</p>"),
    ):
        _apply_wiktionary(editor, "word")

    editor.loadNoteKeepingFocus.assert_called_once()


def test_merge_definition_with_did_you_mean():
    from auto_wiktionary.utils import merge_definition

    assert (
        merge_definition(
            "<p>Word 'xyz' not found. Did you mean:</p><ul><li>...</li></ul>", "New Def"
        )
        == "New Def"
    )
    assert (
        merge_definition("<div><p>Word 'xyz' not found. Did you mean:</p></div>", "New Def")
        == "New Def"
    )
    assert merge_definition("Word 'xyz' not found. Did you mean:</p>", "New Def") == "New Def"


def test_merge_definition_pronunciation_overlap():
    from auto_wiktionary.utils import merge_definition

    assert (
        merge_definition("<p>pron</p><p>other</p>", "<p>pron</p><p>new def</p>")
        == "<p>pron</p><p>new def</p><p>other</p>"
    )
    assert (
        merge_definition("<div><p>pron</p><p>other</p></div>", "<p>pron</p><p>new def</p>")
        == "<p>pron</p><p>new def</p><p>other</p></div>"
    )


def test_merge_definition_with_br():
    from auto_wiktionary.utils import merge_definition

    assert merge_definition("<br>", "New Def") == "New Def"
    assert merge_definition("<div><br></div>", "New Def") == "New Def"


def test_parse_wiktionary_html_no_results():
    from auto_wiktionary.utils import parse_wiktionary_html

    assert parse_wiktionary_html("<div><p>some content</p></div>", "ja") == ""


def test_parse_wiktionary_html_inline_reading():
    from auto_wiktionary.utils import parse_wiktionary_html

    html_with_reading = """
    <h2><span id="Japanese">Japanese</span></h2>
    <div>
        <span class="Latn" lang="ja-Latn">reading</span>。
        <ol>
            <li>Definition 1</li>
        </ol>
    </div>
    """
    parse_wiktionary_html(html_with_reading, "ja")
