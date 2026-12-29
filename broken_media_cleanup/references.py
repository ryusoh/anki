"""Remove exact local media references without rewriting the surrounding HTML."""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser
from unicodedata import normalize
from urllib.parse import unquote

_MEDIA = re.compile(r"\[sound:|<(?:img|source|audio|video|object)\b", re.IGNORECASE)
_SOUND = re.compile(r"\[sound:([^\[\]<>]+)\]", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"""\s+([^\s=/>]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?""")
_SOURCES = {
    "img": {"src"},
    "source": {"src"},
    "audio": {"src"},
    "video": {"src", "poster"},
    "object": {"data"},
}


class _References(HTMLParser):
    """Use parser positions to splice the original field, including its exact entities."""

    def __init__(self, field: str, names: set[str]) -> None:
        super().__init__(convert_charrefs=False)
        self.field = field
        self.names = names
        self.lines = [0] + [m.end() for m in re.finditer("\n", field)]
        self.removals: list[tuple[int, int]] = []

    def _offset(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_data(self, data: str) -> None:
        if self.cdata_elem or "[" not in data:
            return
        # HTML entities can split a sound tag across multiple parser callbacks.
        for start in re.finditer(r"\[sound:", data, re.IGNORECASE):
            match = _SOUND.match(self.field, self._offset() + start.start())
            if match and normalize("NFC", unescape(match[1])) in self.names:
                self.removals.append(match.span())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _SOURCES:
            return
        raw = self.get_starttag_text()
        keys = [key for key, _ in attrs]
        if not raw or len(keys) != len(set(keys)):
            return
        targets = {
            key
            for key, value in attrs
            if key in _SOURCES[tag] and value and normalize("NFC", unquote(value)) in self.names
        }
        if not targets:
            return

        start = self._offset()
        end = start + len(raw)
        if tag in ("img", "source") and "srcset" not in keys:
            self.removals.append((start, end))
            return
        if "src" in targets and not (_SOURCES[tag] - targets).intersection(keys):
            close = re.compile(rf"\s*</{tag}\s*>", re.IGNORECASE).match(self.field, end)
            if close:
                self.removals.append((start, close.end()))
                return
        # Preserve fallback text and any alternate sources in the container.
        tokens = list(_ATTRIBUTE.finditer(raw))
        if [token[1].lower() for token in tokens] == keys:
            for token in tokens:
                if token[1].lower() in targets:
                    self.removals.append((start + token.start(), start + token.end()))


def remove_references(field: str, names: set[str]) -> str:
    if not names or not _MEDIA.search(field):
        return field
    parser = _References(field, {normalize("NFC", name) for name in names})
    parser.feed(field)
    parser.close()
    if not parser.removals:
        return field
    pieces = []
    cursor = 0
    for start, end in parser.removals:
        pieces.append(field[cursor:start])
        cursor = end
    return "".join(pieces) + field[cursor:]
