from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import toggle_bottom_pane as pane


@pytest.fixture
def browser(monkeypatch):
    deck = SimpleNamespace()
    context = type("DeckBrowserBottomBar", (), {})()
    context.deck_browser = deck
    web = Mock(_bridge_context=context, _domDone=True)
    web.isHidden.return_value = True
    deck.bottom = SimpleNamespace(web=web)
    deck.drawLinks = ["original"]
    window = SimpleNamespace(state="deckBrowser", deckBrowser=deck, bottomWeb=web)
    monkeypatch.setattr(pane, "mw", window)
    monkeypatch.setattr(pane, "bottom_visible", False)
    monkeypatch.setattr(pane, "_buttons_pending", False)

    def draw(browser):
        web.render(browser.drawLinks.copy())

    deck._drawButtons = lambda: pane.draw_deck_buttons(deck, _old=draw)
    return deck


def test_repeated_hidden_refreshes_draw_current_buttons_once_on_reveal(browser):
    web = browser.bottom.web
    browser._drawButtons()
    browser._drawButtons()
    web.render.assert_not_called()
    browser.drawLinks.append("new")
    pane.toggle_bottom_pane_logic()
    web.render.assert_called_once_with(["original", "new"])
    web.setVisible.assert_called_with(True)
    web.adjustHeightToFit.assert_called_once_with()
    pane.toggle_bottom_pane_logic()
    pane.toggle_bottom_pane_logic()
    web.render.assert_called_once()


@pytest.mark.parametrize("case", ["first", "other", "visible", "loading", "enabled", "overview"])
def test_first_render_and_non_hidden_refreshes_use_native_draw(browser, case):
    web = browser.bottom.web
    if case == "first":
        web._bridge_context = None
    elif case == "other":
        web._bridge_context.deck_browser = object()
    elif case == "visible":
        web.isHidden.return_value = False
    elif case == "loading":
        web._domDone = False
    elif case == "enabled":
        pane.bottom_visible = True
    else:
        pane.mw.state = "overview"
    browser._drawButtons()
    web.render.assert_called_once_with(["original"])


def test_leaving_decks_discards_pending_draw_and_shows_review_controls(browser):
    web = browser.bottom.web
    browser._drawButtons()
    pane.mw.state = "review"
    pane.on_state_did_change("review", "deckBrowser")
    web.setVisible.assert_called_once_with(True)
    pane.mw.state = "overview"
    pane.on_state_did_change("overview", "review")
    pane.toggle_bottom_pane_logic()
    web.render.assert_not_called()
    pane.mw.state = "deckBrowser"
    pane.on_state_did_change("deckBrowser", "overview")
    web.render.assert_not_called()


def test_native_draw_supersedes_pending_refresh(browser):
    web = browser.bottom.web
    browser._drawButtons()
    web.render.assert_not_called()
    web._bridge_context = None
    browser._drawButtons()
    web.render.assert_called_once()
    pane.toggle_bottom_pane_logic()
    web.render.assert_called_once()
