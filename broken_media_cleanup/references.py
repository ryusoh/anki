"""Remove or redirect exact local references without rewriting the surrounding HTML."""

from __future__ import annotations

import re
import stat
from abc import ABC, abstractmethod
from collections import Counter
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote, unquote

from .cleanup import is_media_name
from .empty_markup import GAP, VOID_TAGS, prune_empty_markup

_MEDIA = re.compile(r"\[sound:|<(?:img|source|audio|video|object)\b", re.IGNORECASE)
_SOUND = re.compile(r"\[sound:([^\[\]<>]+)\]", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"""\s+([^\s=/>]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_SOURCES = {
    "img": {"src"},
    "source": {"src"},
    "audio": {"src"},
    "video": {"src", "poster"},
    "object": {"data"},
}
_HIDDEN_STYLE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))\s*"
    r"(?:!\s*important\s*)?(?:;|$)",
    re.IGNORECASE,
)


class _MediaParser(HTMLParser, ABC):
    """Use parser positions to splice the original field, including its exact entities."""

    def __init__(self, field: str) -> None:
        super().__init__(convert_charrefs=False)
        self.field = field
        self.lines = [0] + [m.end() for m in re.finditer("\n", field)]
        self.edits: list[tuple[int, int, str]] = []

    def render(self, *, removing: bool = False) -> str:
        self.feed(self.field)
        self.close()
        if not self.edits:
            return self.field
        pieces: list[str] = []
        cursor = 0
        mark = removing and GAP not in self.field
        for start, end, value in self.edits:
            if mark and self.field[start] in "[<":
                value = GAP
            pieces.extend((self.field[cursor:start], value))
            cursor = end
        text = "".join(pieces) + self.field[cursor:]
        return prune_empty_markup(text) if mark and GAP in text else text

    def _offset(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_data(self, data: str) -> None:
        if self.cdata_elem or "[" not in data:
            return
        # HTML entities can split a sound tag across multiple parser callbacks.
        for start in re.finditer(r"\[sound:", data, re.IGNORECASE):
            match = _SOUND.match(self.field, self._offset() + start.start())
            if match:
                self._sound(normalize("NFC", unescape(match[1])), match)

    @abstractmethod
    def _sound(self, name: str, match: re.Match[str]) -> None: ...


class _References(_MediaParser):
    def __init__(
        self, field: str, names: set[str], redirects: dict[str, str] | None = None
    ) -> None:
        super().__init__(field)
        self.names = names
        self.redirects = redirects
        self.counts: Counter[str] = Counter()

    def _sound(self, name: str, match: re.Match[str]) -> None:
        if name in self.names:
            if self.redirects is None:
                self.edits.append((*match.span(), ""))
            else:
                self.edits.append((*match.span(1), escape(self.redirects[name], quote=False)))
                self.counts[name] += 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _SOURCES:
            return
        raw = self.get_starttag_text()
        keys = [key for key, _ in attrs]
        if not raw or len(keys) != len(set(keys)):
            return
        targets = {
            key: normalize("NFC", unquote(value))
            for key, value in attrs
            if key in _SOURCES[tag] and value and normalize("NFC", unquote(value)) in self.names
        }
        if not targets:
            return

        start = self._offset()
        end = start + len(raw)
        if self.redirects is not None:
            tokens = list(_ATTRIBUTE.finditer(raw))
            if [token[1].lower() for token in tokens] == keys:
                for token in tokens:
                    name = targets.get(token[1].lower())
                    if name and token[2]:
                        pad = int(token[2][0] in "\"'")
                        value = quote(self.redirects[name], safe="")
                        self.edits.append(
                            (start + token.start(2) + pad, start + token.end(2) - pad, value)
                        )
                        self.counts[name] += 1
            return
        if tag in ("img", "source") and "srcset" not in keys:
            self.edits.append((start, end, ""))
            return
        if tag in ("audio", "video", "object") and not (
            _SOURCES[tag] - targets.keys()
        ).intersection(keys):
            close = re.compile(rf"\s*</{tag}\s*>", re.IGNORECASE).match(self.field, end)
            if close:
                self.edits.append((start, close.end(), ""))
                return
        # Preserve fallback text and any alternate sources in the container.
        tokens = list(_ATTRIBUTE.finditer(raw))
        if [token[1].lower() for token in tokens] == keys:
            for token in tokens:
                if token[1].lower() in targets:
                    self.edits.append((start + token.start(), start + token.end(), ""))


def remove_references(field: str, names: set[str]) -> str:
    if not names or not _MEDIA.search(field):
        return field
    return _References(field, {normalize("NFC", name) for name in names}).render(removing=True)


def redirect_references(field: str, redirects: dict[str, str]) -> tuple[str, Counter[str]]:
    """Replace only the filename spans and report the exact references changed."""
    if not redirects or not _MEDIA.search(field):
        return field, Counter()
    parser = _References(field, set(redirects), redirects)
    return parser.render(), parser.counts


class _Repeated(_MediaParser):
    # Text in inert elements and fallback content is not a standalone media player.
    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + (
        "template",
        "textarea",
        "title",
        "noscript",
        "picture",
        "audio",
        "video",
        "object",
        "iframe",
    )

    def __init__(self, field: str, folder: Path) -> None:
        super().__init__(field)
        self.folder = folder
        self.seen: set[str] = set()
        self.hidden: list[str] = []

    def _reference(self, name: str, start: int, end: int) -> None:
        if (
            not is_media_name(name)
            or name != name.strip()
            or re.search(r"[\x00-\x1f\ufffd/\\:?#{}%]", name)
        ):
            return
        if name not in self.seen:
            self.seen.add(name)
            return
        try:
            if stat.S_ISREG((self.folder / name).lstat().st_mode):
                self.edits.append((start, end, ""))
        except OSError:
            return

    def _sound(self, name: str, match: re.Match[str]) -> None:
        if not self.hidden:
            self._reference(name, *match.span())

    def handle_endtag(self, tag: str) -> None:
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if self.hidden or "hidden" in values or _HIDDEN_STYLE.search(values.get("style") or ""):
            if tag not in VOID_TAGS:
                self.hidden.append(tag)
            return
        if tag not in ("img", "audio", "video", "object"):
            return
        src = values.get("data" if tag == "object" else "src")
        raw = self.get_starttag_text()
        if not src or not raw or len(values) != len(attrs) or {"srcset", "poster"} & values.keys():
            return
        start = self._offset()
        end = start + len(raw)
        if tag != "img":
            close = re.compile(rf"\s*</{tag}\s*>", re.IGNORECASE).match(self.field, end)
            if not close:
                return
            end = close.end()
        self._reference(normalize("NFC", unquote(src)), start, end)


def remove_duplicate_references(field: str, folder: Path) -> tuple[str, int]:
    """Keep the first occurrence of each local media file in this field."""
    first = _MEDIA.search(field)
    # Separate clozes in one field may render on different cards.
    if not first or not _MEDIA.search(field, first.end()) or re.search(r"{{c\d+::", field, re.I):
        return field, 0
    parser = _Repeated(field, folder)
    return parser.render(removing=True), len(parser.edits)
