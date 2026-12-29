"""Prune only markup whose contents were removed in this edit."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser

_BLOCK = frozenset("blockquote center div li ol p ul".split())
_WRAPPERS = _BLOCK | frozenset(
    "b big del em font i ins mark s small span strike strong sub sup u".split()
)
_BOUNDARIES = _BLOCK | frozenset(
    "address article aside br dd dl dt figure footer h1 h2 h3 h4 h5 h6 header hr main nav pre section table".split()
)
VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
_FORMATTING = frozenset("class style title color face size lang dir align".split())
_CSS_URL = re.compile(r"url\s*\(", re.I)

# A field containing a literal NUL bypasses markup cleanup.
GAP = "\x00"


def _has_text(data: str) -> bool:
    return bool(data.replace("\u200b", "").replace("\ufeff", "").strip())


class _FieldContent(HTMLParser):
    found = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"svg", "math", "canvas"}:
            self.found = True
        for key, value in attrs:
            if not value or not value.strip():
                continue
            if (
                key in {"src", "srcset", "poster", "background", "srcdoc"}
                or (tag == "object" and key == "data")
                or (tag == "img" and key == "alt")
                or (key == "style" and _CSS_URL.search(value))
            ):
                self.found = True

    def handle_data(self, data: str) -> None:
        if self.cdata_elem == "style" and _CSS_URL.search(data):
            self.found = True
        elif not self.cdata_elem and _has_text(data):
            self.found = True


def field_has_content(text: str) -> bool:
    if "<" not in text and "&" not in text:
        return _has_text(text)
    parser = _FieldContent()
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):
        # An unparseable field cannot be confirmed empty.
        return True
    return parser.found


def _emptied(text: str) -> bool:
    return GAP in text and not unescape(text.replace(GAP, "")).strip()


def _removable(tag: str, attrs: list[tuple[str, str | None]]) -> bool:
    allowed = _FORMATTING
    if tag in {"audio", "video", "object"}:
        allowed = allowed | {
            "controls",
            "type",
            "preload",
            "width",
            "height",
            "autoplay",
            "loop",
            "muted",
        }
    elif tag == "a":
        allowed = allowed | {"href", "target", "rel"}
    elif tag not in _WRAPPERS:
        return False
    return all(
        key in allowed and not (key == "style" and _CSS_URL.search(value or ""))
        for key, value in attrs
    )


@dataclass
class _Element:
    tag: str
    opening: str
    removable: bool
    pieces: list[str] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)
    removed_block: bool = False
    ends_inline: bool = False
    pending_break: int | None = None

    def append(self, text: str, tag: str = "", *, empty: bool = False) -> None:
        if text == GAP and tag in _BLOCK:
            self.removed_block = True
            # Only two surviving inline runs need a replacement for the lost boundary.
            if self.ends_inline and self.pending_break is None:
                self.pending_break = len(self.pieces)
            return
        if tag in _BOUNDARIES:
            self.ends_inline = False
            self.pending_break = None
        elif not empty and text and unescape(text.replace(GAP, "")).strip():
            if self.pending_break is not None:
                self.pieces.insert(self.pending_break, "<br>")
                self.pending_break = None
            self.ends_inline = True
        self.pieces.append(text)

    def line_break(self, raw: str) -> None:
        self.lines.append(("".join(self.pieces), raw))
        self.pieces.clear()
        self.ends_inline = False
        self.pending_break = None

    def _content(self) -> str:
        last = "".join(self.pieces)
        if not self.lines:
            return last
        kept = [(line, br) for line, br in self.lines if not _emptied(line)]
        if not _emptied(last):
            # A trailing editor break can be the only thing after the removed media.
            if not kept and not unescape(last).strip():
                return GAP
            kept.append((last, ""))
        if not kept:
            return GAP
        # Retain the original separator between each pair of surviving lines.
        return "".join(line + br for line, br in kept[:-1]) + kept[-1][0]

    def render(self, closing: str) -> str:
        content = self._content()
        if self.removable and (
            _emptied(content) or (self.removed_block and not unescape(content).strip())
        ):
            return GAP
        return self.opening + content + closing


class _Layout(HTMLParser):
    """Copy raw HTML between parser positions, retaining the location of each deletion."""

    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + (
        "pre",
        "code",
        "textarea",
        "template",
        "svg",
        "math",
    )

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=False)
        self.text = text
        self.lines = [0] + [m.end() for m in re.finditer("\n", text)]
        self.stack = [_Element("", "", True)]
        self.cursor = 0

    def _take(self) -> int:
        line, column = self.getpos()
        start = self.lines[line - 1] + column
        self.stack[-1].append(self.text[self.cursor : start])
        return start

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = self.get_starttag_text()
        if tag in ("br", "hr") and raw:
            self.cursor = self._take() + len(raw)
            if tag == "br" and not attrs:
                self.stack[-1].line_break(raw)
            else:
                self.stack[-1].append(raw, tag)
            return
        if not raw or tag in VOID_TAGS:
            return
        self.cursor = self._take() + len(raw)
        self.stack.append(_Element(tag, raw, _removable(tag, attrs)))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("br", "hr"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self.stack[-1].tag != tag:
            return
        start = self._take()
        self.cursor = self.text.index(">", start) + 1
        element = self.stack.pop()
        rendered = element.render(self.text[start : self.cursor])
        self.stack[-1].append(rendered, tag, empty=not (element.ends_inline or element.lines))

    def render(self) -> str:
        self.feed(self.text)
        self.close()
        if len(self.stack) != 1:
            return self.text
        root = self.stack[0]
        root.append(self.text[self.cursor :])
        return root.render("")


def prune_empty_markup(text: str) -> str:
    if "<" not in text:
        # Raw newlines are separators only in plain text. Anki HTML often uses <br>\n.
        root = _Element("", "", True)
        start = 0
        for br in re.finditer(r"\r\n?|\n", text):
            root.lines.append((text[start : br.start()], br[0]))
            start = br.end()
        root.pieces.append(text[start:])
        return root.render("").replace(GAP, "")
    return _Layout(text).render().replace(GAP, "")
