from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import Mock

import aqt
import pytest

import sync_cleanup


@pytest.fixture
def session(monkeypatch):
    hooks = SimpleNamespace(
        profile_did_open=[],
        profile_will_close=[],
        sync_will_start=[],
        sync_did_finish=[],
        reviewer_did_answer_card=[],
        reviewer_did_show_question=[],
        reviewer_will_end=[],
    )
    monkeypatch.setattr(aqt, "gui_hooks", hooks)
    monkeypatch.setattr(aqt, "mw", None, raising=False)
    importlib.reload(sync_cleanup)
    mw = Mock()
    mw.can_auto_sync.return_value = False
    mw.state = "deckBrowser"
    monkeypatch.setattr(aqt, "mw", mw)
    return hooks, mw


def test_sync_defers_one_collection_until_after_anki_refreshes(session):
    hooks, mw = session
    hooks.profile_did_open[0]()
    hooks.sync_will_start[0]()
    mw.progress.single_shot.assert_not_called()
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.assert_called_once()
    delay, callback = mw.progress.single_shot.call_args.args
    assert delay > 0
    mw.garbage_collect_now.assert_not_called()

    callback()
    mw.garbage_collect_now.assert_called_once_with()
    mw.reset.assert_not_called()
    assert not mw.col.method_calls


def test_skips_automatic_open_and_close_syncs_but_runs_for_the_next_manual_sync(session):
    hooks, mw = session
    mw.can_auto_sync.return_value = True
    hooks.profile_did_open[0]()
    hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.assert_not_called()

    hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.assert_called_once()
    mw.progress.single_shot.call_args.args[1]()
    mw.garbage_collect_now.assert_called_once_with()

    mw.progress.single_shot.reset_mock()
    hooks.profile_will_close[0]()
    hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.assert_not_called()


@pytest.mark.parametrize("interrupt", ["profile_switch", "unloaded", "another_sync"])
def test_stale_cleanup_does_not_run(session, interrupt):
    hooks, mw = session
    hooks.profile_did_open[0]()
    hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()
    callback = mw.progress.single_shot.call_args.args[1]

    if interrupt == "profile_switch":
        hooks.profile_will_close[0]()
        hooks.profile_did_open[0]()
    elif interrupt == "unloaded":
        mw.col = None
    else:
        hooks.sync_will_start[0]()
    callback()
    mw.garbage_collect_now.assert_not_called()

    if interrupt == "another_sync":
        hooks.sync_did_finish[0]()
        mw.progress.single_shot.call_args.args[1]()
        mw.garbage_collect_now.assert_called_once_with()


def test_unloaded_collection_at_finish_does_not_queue_a_timer(session):
    hooks, mw = session
    hooks.profile_did_open[0]()
    hooks.sync_will_start[0]()
    mw.col = None
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.assert_not_called()


def sync(hooks):
    hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()


@pytest.mark.parametrize("state", ["deckBrowser", "overview", "review"])
def test_manual_sync_rebuilds_toolbar_without_reloading_editor_or_resetting_queues(session, state):
    hooks, mw = session
    hooks.profile_did_open[0]()
    mw.state = state
    mw.reviewer.state = "question"
    mw.reviewer.typeCorrect = None
    mw.web.isVisible.return_value = False
    sync(hooks)
    mw.toolbar.draw.assert_called_once_with()
    mw.toolbar.redraw.assert_not_called()
    mw.reset.assert_not_called()
    mw.moveToState.assert_not_called()
    mw.web.reload.assert_not_called()
    mw.bottomWeb.reload.assert_not_called()
    mw.reviewer.nextCard.assert_not_called()
    assert not mw.editor.mock_calls


@pytest.fixture
def reviewing(session):
    hooks, mw = session
    hooks.profile_did_open[0]()
    mw.state = "review"
    mw.web.isVisible.return_value = True
    reviewer = mw.reviewer
    reviewer.mw = mw
    reviewer.web = mw.web
    reviewer.card = SimpleNamespace(id=27)
    reviewer.state = "question"
    reviewer.typeCorrect = None
    reviewer.typedAnswer = None
    reviewer._reps = 42
    return hooks, mw, reviewer


def show_question(hooks, reviewer, card_id):
    reviewer.previous_card = reviewer.card
    reviewer.card = SimpleNamespace(id=card_id)
    reviewer.state = "question"
    reviewer.typedAnswer = None
    hooks.reviewer_did_show_question[0](reviewer.card)


def test_review_pages_rebuilt_only_on_the_next_natural_card(reviewing):
    hooks, mw, reviewer = reviewing
    sync(hooks)
    sync(hooks)
    assert len(hooks.reviewer_did_answer_card) == 1
    show_question(hooks, reviewer, 27)
    assert reviewer._reps == 42
    reviewer._initWeb.assert_not_called()
    reviewer.nextCard.assert_not_called()

    hooks.reviewer_did_answer_card[0](reviewer, reviewer.card, 3)
    assert reviewer._reps is None  # Anki's nextCard() initializes both pages.
    reviewer._reps = 1
    show_question(hooks, reviewer, 28)
    assert not hooks.reviewer_did_answer_card
    reviewer.nextCard.assert_not_called()


@pytest.mark.parametrize("end", ["reviewer_will_end", "profile_will_close"])
def test_leaving_review_cancels_deferred_rebuild(reviewing, end):
    hooks, mw, reviewer = reviewing
    sync(hooks)
    getattr(hooks, end)[0]()
    assert not hooks.reviewer_did_answer_card
    assert reviewer._reps == 42


@pytest.mark.parametrize("new_id", [27, 28])
def test_revealed_answer_is_restored_only_for_the_same_card(reviewing, new_id):
    hooks, mw, reviewer = reviewing
    reviewer.state = "answer"
    reviewer.typedAnswer = "partial answer"
    sync(hooks)
    show_question(hooks, reviewer, new_id)
    for call in mw.progress.single_shot.call_args_list:
        call.args[1]()
    if new_id == 27:
        reviewer._showAnswer.assert_called_once_with()
        assert reviewer.typedAnswer == "partial answer"
    else:
        reviewer._showAnswer.assert_not_called()
        assert reviewer.typedAnswer is None


@pytest.mark.parametrize("late", [True, False])
def test_restore_typing_even_if_webview_returns_after_native_redraw(reviewing, late):
    hooks, mw, reviewer = reviewing
    reviewer.typeCorrect = "answer"
    sync(hooks)
    read = mw.web.evalWithCallback.call_args.args[1]
    if not late:
        read('par"tial')
    show_question(hooks, reviewer, 27)
    if late:
        read('par"tial')
    mw.web.eval.assert_called_once()
    assert r'par\"tial' in mw.web.eval.call_args.args[0]
    reviewer._showAnswer.assert_not_called()


def test_late_input_never_follows_a_card_change_or_profile_close(reviewing):
    hooks, mw, reviewer = reviewing
    reviewer.typeCorrect = "answer"
    sync(hooks)
    read = mw.web.evalWithCallback.call_args.args[1]
    show_question(hooks, reviewer, 28)
    read("private")
    sync(hooks)
    read = mw.web.evalWithCallback.call_args.args[1]
    show_question(hooks, reviewer, 28)
    hooks.profile_will_close[0]()
    read("private")
    mw.web.eval.assert_not_called()


def test_unavailable_webview_does_not_interrupt_anki_sync_or_cleanup(reviewing):
    hooks, mw, reviewer = reviewing
    mw.web.isVisible.side_effect = RuntimeError("WebView removed")
    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    mw.garbage_collect_now.assert_called_once_with()
    assert not hooks.reviewer_did_answer_card


def test_new_sync_cancels_a_delayed_answer_restore(reviewing):
    hooks, mw, reviewer = reviewing
    reviewer.state = "answer"
    sync(hooks)
    show_question(hooks, reviewer, 27)
    restore = mw.progress.single_shot.call_args.args[1]
    hooks.sync_will_start[0]()
    restore()
    reviewer._showAnswer.assert_not_called()


@pytest.fixture
def chromium(session, monkeypatch):
    hooks, mw = session
    qt = Mock()
    monkeypatch.setattr(aqt, "qt", qt)
    page = mw.web.page.return_value
    page.isLoading.return_value = False
    page.devToolsPage.return_value = None
    mw.web.isVisible.return_value = True
    hooks.profile_did_open[0]()
    return hooks, mw, qt, page


def test_manual_sync_collects_only_the_main_renderer_after_reset(chromium):
    hooks, mw, qt, page = chromium
    sync(hooks)
    page.setDevToolsPage.assert_not_called()
    mw.progress.single_shot.call_args.args[1]()

    tools = qt.QWebEnginePage.return_value
    page.setDevToolsPage.assert_called_once_with(tools)
    script = qt.QWebEngineScript.return_value
    tools.scripts().insert.assert_called_once_with(script)
    assert "HeapProfiler.collectGarbage" in script.setSourceCode.call_args.args[0]
    page.runJavaScript.assert_not_called()
    page.scripts.assert_not_called()
    page.profile.assert_not_called()
    mw.web.reload.assert_not_called()
    mw.garbage_collect_now.assert_called_once_with()
    assert not mw.editor.mock_calls

    page.devToolsPage.return_value = tools
    tools.windowCloseRequested.connect.call_args.args[0]()
    page.setDevToolsPage.assert_called_with(None)
    tools.deleteLater.assert_called_once_with()


@pytest.mark.parametrize("reason", ["hidden", "loading", "inspected", "other_state"])
def test_chromium_skips_busy_or_unrelated_pages(chromium, reason):
    hooks, mw, qt, page = chromium
    if reason == "hidden":
        mw.web.isVisible.return_value = False
    elif reason == "loading":
        page.isLoading.return_value = True
    elif reason == "inspected":
        page.devToolsPage.return_value = Mock()
    else:
        mw.state = "resetRequired"

    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    qt.QWebEnginePage.assert_not_called()
    page.setDevToolsPage.assert_not_called()
    mw.garbage_collect_now.assert_called_once_with()


@pytest.mark.parametrize("end", ["profile_will_close", "sync_will_start", "timeout"])
def test_chromium_releases_only_its_own_helper(chromium, end):
    hooks, mw, qt, page = chromium
    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    tools = qt.QWebEnginePage.return_value
    timeout = qt.QTimer.singleShot.call_args.args[1]
    page.devToolsPage.return_value = Mock()  # A separate inspector took over.
    if end == "timeout":
        timeout()
    else:
        getattr(hooks, end)[0]()
    timeout()
    tools.windowCloseRequested.connect.call_args.args[0]()
    tools.deleteLater.assert_called_once_with()
    page.setDevToolsPage.assert_called_once_with(tools)


def test_chromium_old_timeout_cannot_detach_a_new_helper(chromium):
    hooks, mw, qt, page = chromium
    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    old_timeout = qt.QTimer.singleShot.call_args.args[1]
    second = qt.QWebEnginePage.return_value = Mock()
    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    old_timeout()
    second.deleteLater.assert_not_called()
    page.devToolsPage.side_effect = RuntimeError("target destroyed")
    qt.QTimer.singleShot.call_args.args[1]()
    second.deleteLater.assert_called_once_with()


def test_chromium_setup_failure_still_disposes_temporary_page(chromium):
    hooks, mw, qt, page = chromium
    page.setDevToolsPage.side_effect = RuntimeError("page removed")
    sync(hooks)
    mw.progress.single_shot.call_args.args[1]()
    qt.QWebEnginePage.return_value.deleteLater.assert_called_once_with()
    mw.garbage_collect_now.assert_called_once_with()


def test_preexisting_cleanup_can_close_profile_after_chromium_update(session):
    hooks, mw = session
    hooks.profile_did_open[0]()
    del sync_cleanup._cleanup._chromium
    hooks.profile_will_close[0]()
    sync(hooks)
    mw.progress.single_shot.assert_not_called()


@pytest.mark.parametrize("upgrade_during_sync", [False, True])
def test_preexisting_cleanup_can_complete_sync_after_chromium_update(chromium, upgrade_during_sync):
    hooks, mw, qt, page = chromium
    if upgrade_during_sync:
        hooks.sync_will_start[0]()
    del sync_cleanup._cleanup._chromium
    if not upgrade_during_sync:
        hooks.sync_will_start[0]()
    hooks.sync_did_finish[0]()
    mw.progress.single_shot.call_args.args[1]()
    mw.garbage_collect_now.assert_called_once_with()
    page.setDevToolsPage.assert_called_once_with(qt.QWebEnginePage.return_value)
    hooks.profile_will_close[0]()
    qt.QWebEnginePage.return_value.deleteLater.assert_called_once_with()
