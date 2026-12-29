from types import SimpleNamespace

import pytest

from enhance_main_window import addon_assets

GLASS = "animated_glass_background/web/glass_effect.js"
GOVERNOR = "background_cpu_governor/web/governor.js"
D3 = "review_heatmap/web/d3.min.js"
HEATMAP = "review_heatmap/web/anki-review-heatmap.js"


@pytest.fixture
def page(tmp_path, monkeypatch):
    for path in (GLASS, GOVERNOR, D3, HEATMAP):
        script = tmp_path / path
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("first()")
    window = SimpleNamespace(deckBrowser=object(), overview=object())
    monkeypatch.setattr(addon_assets, "mw", window)
    monkeypatch.setattr(addon_assets, "_ROOT", tmp_path)
    return window


def content():
    return SimpleNamespace(
        js=["js/webview.js", f"/_addons/{GLASS}", f"/_addons/{GOVERNOR}", "/_addons/other/x.js"],
        body=f'<script src="/_addons/{D3}"></script><script src="/_addons/{HEATMAP}"></script>',
    )


def test_navigation_versions_only_known_scripts_and_tracks_edits(page, tmp_path):
    first = content()
    addon_assets.version_scripts(first, page.deckBrowser)
    assert first.js[0] == "js/webview.js"
    assert first.js[1].startswith(f"/_addons/{GLASS}?emw=")
    assert first.js[2].startswith(f"/_addons/{GOVERNOR}?emw=")
    assert first.js[3] == "/_addons/other/x.js"
    for path in (D3, HEATMAP):
        assert f'src="/_addons/{path}?emw=' in first.body
    second = content()
    addon_assets.version_scripts(second, page.overview)
    addon_assets.version_scripts(second, page.overview)
    assert first == second
    (tmp_path / HEATMAP).write_text("changed()")
    updated = content()
    addon_assets.version_scripts(updated, page.overview)
    assert updated.js == first.js
    assert updated.body != first.body


def test_unrelated_view_missing_script_and_existing_queries_are_untouched(page, tmp_path):
    other = content()
    addon_assets.version_scripts(other, object())
    assert other == content()
    (tmp_path / D3).unlink()
    other.js[1] += "?other=1"
    addon_assets.version_scripts(other, page.deckBrowser)
    assert other.js[1].endswith("?other=1")
    assert f'src="/_addons/{D3}"' in other.body


@pytest.mark.parametrize(
    "kind, owner, view",
    [
        ("DeckBrowserBottomBar", "deck_browser", "deckBrowser"),
        ("OverviewBottomBar", "overview", "overview"),
    ],
)
def test_bottom_bar_reuses_its_main_views_scripts(page, kind, owner, view):
    context = type(kind, (), {})()
    setattr(context, owner, getattr(page, view))
    toolbar = content()
    toolbar.body = "<button>Action</button>"
    main = content()
    addon_assets.version_scripts(main, getattr(page, view))
    addon_assets.version_scripts(toolbar, context)
    assert toolbar.js == main.js
    setattr(context, owner, object())
    other = content()
    addon_assets.version_scripts(other, context)
    assert other == content()


def test_early_webviews_before_deck_browser_setup(monkeypatch):
    monkeypatch.setattr(addon_assets, "mw", SimpleNamespace())
    data = content()
    addon_assets.version_scripts(data, None)
    addon_assets.version_scripts(data, object())
    assert data == content()


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "revalidated",
        "no-query",
        "changed",
        "not-export",
        "other-script",
        "no-store",
        "failed",
    ],
)
def test_only_successful_current_versioned_exports_are_cacheable(case, page, tmp_path, monkeypatch):
    data = content()
    addon_assets.version_scripts(data, page.deckBrowser)
    url, _, query = data.js[1].partition("?")
    if case == "changed":
        (tmp_path / GLASS).write_text("changed()")
    request = SimpleNamespace(path=GLASS if case != "other-script" else "other/web/glass_effect.js")
    http = SimpleNamespace(
        path=url if case != "not-export" else f"/{GLASS}",
        query_string=b"" if case == "no-query" else query.encode(),
        method="GET",
    )
    monkeypatch.setattr(addon_assets, "mediasrv", SimpleNamespace(request=http))
    policy = "no-store" if case == "no-store" else "no-cache, max-age=0"
    response = SimpleNamespace(
        status_code={"failed": 404, "revalidated": 304}.get(case, 200),
        headers={"Cache-Control": policy},
    )
    assert addon_assets.serve_script(request, lambda req: response) is response
    assert response.headers["Cache-Control"] == (
        "private, max-age=300" if case in ("valid", "revalidated") else policy
    )


def deck_page():
    from enhance_main_window.htmlAndCss import js

    page = content()
    page.head = "<style>body{margin:0}</style>"
    page.js[1:1] = ["js/vendor/jquery.min.js", "js/vendor/jquery-ui.min.js", "js/deckbrowser.js"]
    page.js.pop()
    page.body = f"<script>{js}</script>" + page.body
    return page


def test_deck_drag_setup_runs_once_after_parsing_and_keeps_script_order(page):
    data = deck_page()
    addon_assets.version_scripts(data, page.deckBrowser)
    assert data.js[0] == "js/webview.js"
    assert data.js[1].startswith(f"/_addons/{GLASS}?emw=")
    assert data.js[2].startswith(f"/_addons/{GOVERNOR}?emw=")
    assert len(data.js) == 3
    jquery = '<script defer src="/_anki/js/vendor/jquery.min.js"></script>'
    ui = '<script defer src="/_anki/js/vendor/jquery-ui.min.js"></script>'
    assert data.head.endswith(jquery + ui)
    assert data.body.count('document.addEventListener("DOMContentLoaded", init,') == 1
    assert "dragColumn:" in data.body
    addon_assets.version_scripts(data, page.deckBrowser)
    assert data.head.count(jquery) == data.head.count(ui) == 1


@pytest.mark.parametrize(
    "case", ["overview", "toolbar", "no-header", "extra", "reordered", "inline", "external"]
)
def test_preserve_script_dependencies_outside_known_deck_page(page, case):
    data = deck_page()
    ctx = page.deckBrowser
    if case == "overview":
        ctx = page.overview
    if case == "toolbar":
        ctx = type("DeckBrowserBottomBar", (), {"deck_browser": ctx})()
    if case == "no-header":
        data.body = "<main></main>"
    if case == "extra":
        data.js.append("/_addons/other/consumer.js")
    if case == "reordered":
        data.js[1], data.js[2] = data.js[2], data.js[1]
    if case == "inline":
        data.body += "<script>$('.row').draggable()</script>"
    if case == "external":
        data.body += "<SCRIPT src='/_addons/other/consumer.js'></SCRIPT>"
    before = data.js[:4]
    addon_assets.version_scripts(data, ctx)
    assert data.js[:4] == before
    assert "defer" not in data.head
