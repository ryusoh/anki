"""Remove or redirect exact local references without rewriting the surrounding HTML."""

from __future__ import annotations

import re
from collections import Counter
from html import escape, unescape
from html.parser import HTMLParser
from unicodedata import normalize
from urllib.parse import quote, unquote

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


class _References(HTMLParser):
    """Use parser positions to splice the original field, including its exact entities."""

    def __init__(
        self, field: str, names: set[str], redirects: dict[str, str] | None = None
    ) -> None:
        super().__init__(convert_charrefs=False)
        self.field = field
        self.names = names
        self.lines = [0] + [m.end() for m in re.finditer("\n", field)]
        self.edits: list[tuple[int, int, str]] = []
        self.redirects = redirects
        self.counts: Counter[str] = Counter()

    def render(self) -> str:
        self.feed(self.field)
        self.close()
        if not self.edits:
            return self.field
        pieces: list[str] = []
        cursor = 0
        for start, end, value in self.edits:
            pieces.extend((self.field[cursor:start], value))
            cursor = end
        return "".join(pieces) + self.field[cursor:]

    def _offset(self) -> int:
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_data(self, data: str) -> None:
        if self.cdata_elem or "[" not in data:
            return
        # HTML entities can split a sound tag across multiple parser callbacks.
        for start in re.finditer(r"\[sound:", data, re.IGNORECASE):
            match = _SOUND.match(self.field, self._offset() + start.start())
            if not match:
                continue
            name = normalize("NFC", unescape(match[1]))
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
        if "src" in targets and not (_SOURCES[tag] - targets.keys()).intersection(keys):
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
    return _References(field, {normalize("NFC", name) for name in names}).render()


def redirect_references(field: str, redirects: dict[str, str]) -> tuple[str, Counter[str]]:
    """Replace only the filename spans and report the exact references changed."""
    if not redirects or not _MEDIA.search(field):
        return field, Counter()
    parser = _References(field, set(redirects), redirects)
    return parser.render(), parser.counts
