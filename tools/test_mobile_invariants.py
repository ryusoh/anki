"""Deterministic checks for mobile viewport and font-preload HTML invariants."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HTML_ENTRYPOINTS = (
    "index.html",
    "graph/index.html",
    "terminal/index.html",
)
FONT_PRELOAD_ENTRYPOINTS = ("terminal/index.html",)
VIEWPORT_RE = re.compile(
    r'<meta\s+[^>]*name="viewport"[^>]*content="([^"]+)"',
    re.IGNORECASE | re.DOTALL,
)
FONT_PRELOAD_RE = re.compile(
    r'<link\s+[^>]*rel="preload"[^>]*href="[^"]*JetBrainsMono-Regular\.woff2"[^>]*>',
    re.IGNORECASE | re.DOTALL,
)


def _css_rules(css: str, selector: str) -> list[str]:
    """Return declaration blocks for one exact CSS selector."""
    return re.findall(rf"{re.escape(selector)}\s*\{{([^}}]*)\}}", css, re.DOTALL)


def _rule_containing(css: str, selector: str, marker: str) -> str:
    """Return the selector rule containing a distinguishing declaration."""
    rule = next((rule for rule in _css_rules(css, selector) if marker in rule), None)
    assert rule is not None, f"{selector}: missing rule containing {marker!r}"
    return rule


def _assert_full_bleed_video_rule(rule: str) -> None:
    """Check that a fixed video layer extends through both vertical insets."""
    assert re.search(r"top:\s*calc\(-1 \* env\(safe-area-inset-top\)\)", rule)
    assert re.search(r"bottom:\s*calc\(-1 \* env\(safe-area-inset-bottom\)\)", rule)
    assert re.search(r"height:\s*auto", rule)
    assert re.search(r"min-height:\s*0", rule)


def test_html_entrypoints_use_viewport_fit_cover() -> None:
    """All page entrypoints must set viewport-fit=cover so env(safe-area-inset-*) activates."""
    for rel in HTML_ENTRYPOINTS:
        html = (REPO_ROOT / rel).read_text(encoding="utf-8")
        match = VIEWPORT_RE.search(html)
        assert match is not None, f"{rel}: missing <meta name='viewport'>"
        assert "viewport-fit=cover" in match.group(
            1
        ), f"{rel}: viewport meta must contain viewport-fit=cover (got {match.group(1)!r})"


def test_terminal_preloads_jetbrains_mono_regular() -> None:
    """Terminal entrypoint must preserve its JetBrainsMono-Regular.woff2 preload link."""
    for rel in FONT_PRELOAD_ENTRYPOINTS:
        html = (REPO_ROOT / rel).read_text(encoding="utf-8")
        match = FONT_PRELOAD_RE.search(html)
        assert match is not None, f"{rel}: missing JetBrainsMono-Regular.woff2 preload link"
        tag = match.group(0)
        assert 'as="font"' in tag, f"{rel}: font preload missing as='font'"
        assert "crossorigin" in tag, f"{rel}: font preload missing crossorigin"


def test_main_mobile_video_background_covers_both_safe_areas() -> None:
    """The main video layer overrides later terminal viewport sizing on safe-area devices."""
    css = (REPO_ROOT / "css/main_index.css").read_text(encoding="utf-8")
    rule = _rule_containing(css, "body.body-main .video-background", "safe-area-inset-bottom")
    _assert_full_bleed_video_rule(rule)


def test_terminal_mobile_backdrops_cover_both_safe_areas() -> None:
    """Terminal static and video backdrops extend without moving mobile content."""
    css = (REPO_ROOT / "css/terminal/responsive.css").read_text(encoding="utf-8")
    body_rule = _rule_containing(css, "body.body-terminal", "background: transparent")
    assert "background: transparent !important" in body_rule

    static_rule = _rule_containing(css, "body.body-terminal::before", "mobile_bg.jpg")
    assert re.search(r"display:\s*block\s*!important", static_rule)
    assert re.search(r"top:\s*0", static_rule)
    assert re.search(r"bottom:\s*0", static_rule)
    assert re.search(r"height:\s*auto", static_rule)
    assert re.search(r"background-size:\s*cover", static_rule)

    safe_static_rule = _rule_containing(css, "body.body-terminal::before", "safe-area-inset-bottom")
    assert re.search(r"top:\s*calc\(-1 \* env\(safe-area-inset-top\)\)", safe_static_rule)
    assert re.search(r"bottom:\s*calc\(-1 \* env\(safe-area-inset-bottom\)\)", safe_static_rule)

    video_rule = _rule_containing(
        css, "body.body-terminal .video-background", "safe-area-inset-bottom"
    )
    _assert_full_bleed_video_rule(video_rule)


def test_graph_footer_clears_bottom_safe_area() -> None:
    """The graph footer adds its bottom inset to the existing 10px offset."""
    css = (REPO_ROOT / "css/graph.css").read_text(encoding="utf-8")
    rule = _rule_containing(css, "footer", "safe-area-inset-bottom")
    assert re.search(r"bottom:\s*calc\(10px \+ env\(safe-area-inset-bottom\)\)", rule)
