import unittest.mock as mock
import pytest
import aqt

from anki_connect import edit


def test_history():
    hist = edit.History()
    n1 = mock.MagicMock(id=101)
    n2 = mock.MagicMock(id=102)
    n3 = mock.MagicMock(id=103)

    hist.append(n1)
    hist.append(n2)
    hist.append(n3)

    assert hist.note_ids == [101, 102, 103]

    assert hist.has_note_to_left_of(n2) is True
    assert hist.has_note_to_left_of(n1) is False

    assert hist.has_note_to_right_of(n2) is True
    assert hist.has_note_to_right_of(n3) is False

    with mock.patch("anki_connect.edit.get_note_by_note_id", side_effect=lambda nid: f"Note_{nid}"):
        assert hist.get_note_to_left_of(n2) == "Note_101"
        assert hist.get_note_to_right_of(n2) == "Note_103"
        assert hist.get_last_note() == "Note_103"

    with mock.patch("anki_connect.edit.filter_valid_note_ids", return_value=[101, 103]):
        hist.remove_invalid_notes()
        assert hist.note_ids == [101, 103]


def test_ready_cards_adapter():
    c1, c2, c3 = mock.MagicMock(id=1), mock.MagicMock(id=2), mock.MagicMock(id=3)
    adapter = edit.ReadyCardsAdapter([c1, c2, c3])

    assert adapter.get_current_card() == c1
    assert adapter.can_select_previous_card() is False
    assert adapter.can_select_next_card() is True

    adapter.select_next_card()
    assert adapter.get_current_card() == c2
    assert adapter.can_select_previous_card() is True
    assert adapter.can_select_next_card() is True

    adapter.select_previous_card()
    assert adapter.get_current_card() == c1


def test_decent_previewer():
    c1, c2 = mock.MagicMock(id=1), mock.MagicMock(id=2)
    adapter = edit.ReadyCardsAdapter([c1, c2])

    with mock.patch("aqt.browser.previewer.MultiCardPreviewer.__init__", return_value=None):
        previewer = edit.DecentPreviewer(adapter)
        previewer.render_card = mock.MagicMock()
        previewer._state = "question"
        previewer._show_both_sides = False

        assert previewer.card() == c1
        assert previewer.card_changed() is True
        assert previewer.card_changed() is False

        assert previewer._should_enable_next() is True
        previewer._on_next_card()
        assert adapter.get_current_card() == c2
        previewer.render_card.assert_called_once()


def test_trigger_search_for_dialog_history_notes():
    edit.history.note_ids = [10, 20]
    ctx = mock.MagicMock()

    edit.trigger_search_for_dialog_history_notes(ctx, use_history_order=True)
    assert ctx.search == "nid:10 or nid:20"
    assert "case c.nid" in ctx.order

    edit.trigger_search_for_dialog_history_notes(ctx, use_history_order=False)
    assert ctx.search == "nid:10 or nid:20"


def test_edit_dialog_registration():
    dict_dialogs = {}
    with (
        mock.patch.object(aqt.dialogs, "_dialogs", dict_dialogs),
        mock.patch.object(aqt.dialogs, "register_dialog") as mock_reg,
    ):
        edit.Edit.register_with_anki()
        mock_reg.assert_called_once_with(edit.DOMAIN_PREFIX + "Edit", edit.Edit)


def test_open_dialog_and_show_note_with_id():
    with (
        mock.patch("anki_connect.edit.get_note_by_note_id", return_value="note_obj"),
        mock.patch.object(aqt.dialogs, "open", return_value="dialog_instance") as mock_open,
    ):
        res = edit.Edit.open_dialog_and_show_note_with_id(123)
        assert res == "dialog_instance"
        mock_open.assert_called_once_with(edit.DOMAIN_PREFIX + "Edit", "note_obj")


def test_edit_instance_methods():
    mock_note = mock.MagicMock(id=101)
    mock_note.cards.return_value = [mock.MagicMock(id=1, queue=0)]

    mock_ui = mock.MagicMock()
    mock_editor = mock.MagicMock()

    with (
        mock.patch("aqt.forms.editcurrent.Ui_Dialog", return_value=mock_ui),
        mock.patch.object(aqt.editor, "Editor", return_value=mock_editor),
        mock.patch("aqt.utils.restoreGeom"),
        mock.patch("aqt.utils.saveGeom"),
        mock.patch("aqt.dialogs.markClosed"),
        mock.patch("anki_connect.edit.history.remove_invalid_notes"),
        mock.patch.object(edit.Edit, "bring_to_foreground"),
    ):
        ed = edit.Edit(mock_note)
        assert ed.note == mock_note
        assert ed.editor == mock_editor
        assert mock_editor.set_note.call_count == 1
        mock_editor.set_note.assert_called_with(mock_note)

        # Test reopen
        new_note = mock.MagicMock(id=102)
        new_note.cards.return_value = []
        ed.reopen(new_note)
        assert ed.note == new_note

        # Test hooks and actions
        changes = mock.MagicMock(note_text=True)
        with mock.patch.object(ed, "reload_notes_after_user_action_elsewhere") as mock_reload:
            ed.on_operation_did_execute(changes, handler=None)
            mock_reload.assert_called_once()

        with mock.patch.object(ed, "enable_disable_next_and_previous_buttons") as mock_enable:
            ed.editor_did_load_note(mock_editor)
            mock_enable.assert_called_once()

        # Test navigation actions
        with (
            mock.patch("anki_connect.edit.history.has_note_to_left_of", return_value=True),
            mock.patch("anki_connect.edit.history.get_note_to_left_of", return_value=mock_note),
            mock.patch.object(ed, "show_note") as mock_show,
        ):
            ed.show_previous()
            mock_show.assert_called_with(mock_note)

        with (
            mock.patch("anki_connect.edit.history.has_note_to_right_of", return_value=True),
            mock.patch("anki_connect.edit.history.get_note_to_right_of", return_value=mock_note),
            mock.patch.object(ed, "show_note") as mock_show,
        ):
            ed.show_next()
            mock_show.assert_called_with(mock_note)

        # Test preview
        ed.note.cards.return_value = [mock.MagicMock(id=1)]
        with mock.patch("anki_connect.edit.DecentPreviewer"):
            previewer_inst = ed.show_preview()
            assert previewer_inst is not None

        # Test cleanup and closeEvent
        mock_editor.call_after_note_saved.side_effect = lambda cb: cb()
        ed.closeEvent(mock.MagicMock())
        mock_editor.cleanup.assert_called_once()


def test_edit_reload_notes_after_user_action_elsewhere():
    mock_note = mock.MagicMock(id=101)
    mock_ui = mock.MagicMock()
    mock_editor = mock.MagicMock()

    with (
        mock.patch("aqt.forms.editcurrent.Ui_Dialog", return_value=mock_ui),
        mock.patch("aqt.editor.Editor", return_value=mock_editor),
        mock.patch("aqt.utils.restoreGeom"),
        mock.patch("anki_connect.edit.history.remove_invalid_notes"),
        mock.patch.object(edit.Edit, "bring_to_foreground"),
    ):
        ed = edit.Edit(mock_note)

        # Reload success
        ed.reload_notes_after_user_action_elsewhere()
        mock_note.load.assert_called()

        # Reload throws NotFoundError -> fallback to history
        mock_note.load.side_effect = edit.NotFoundError
        fallback_note = mock.MagicMock(id=100)
        fallback_note.cards.return_value = []
        with mock.patch("anki_connect.edit.history.get_last_note", return_value=fallback_note):
            ed.reload_notes_after_user_action_elsewhere()
            assert ed.note == fallback_note


def test_browser_will_search_classmethod():
    ctx = mock.MagicMock(search=edit.Edit.dialog_search_tag)
    ctx.browser.table._state.sort_column = edit.Edit.dialog_search_tag

    with mock.patch("anki_connect.edit.trigger_search_for_dialog_history_notes") as mock_trig:
        edit.Edit.browser_will_search(ctx)
        mock_trig.assert_called_once_with(search_context=ctx, use_history_order=True)
