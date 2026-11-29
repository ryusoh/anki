from __future__ import annotations

import html
import re
from typing import Callable


def extract_search_terms(query: str) -> list[str]:
    """
    Extracts plain text terms from Anki's search query.
    Ignores terms with colons (e.g., deck:Default), negative terms (-word).
    Strips quotes.
    """
    if not query:
        return []

    terms = []
    query = query.replace('"', ' ').replace("'", ' ')

    words = query.split()
    for word in words:
        if ':' in word or word.startswith('-'):
            continue

        word = word.strip('()')
        if word:
            terms.append(word)

    return terms


# Named / decimal / hex character entities: a term match must never fire
# inside one (searching "BSP" must not hit "&nbsp;"). Shared with the
# injected editor JS, so keep it valid in both Python and JS regex syntax.
ENTITY_PATTERN = r"&[a-zA-Z][a-zA-Z0-9]*;|&#[0-9]+;|&#[xX][0-9a-fA-F]+;"

# HTML constructs a term match must never fire inside: tags and entities.
_SKIP_HTML_PATTERN = rf"<[^>]+>|{ENTITY_PATTERN}"


def highlight_text(text: str, terms: list[str]) -> str:
    """
    Wraps matched terms in the text with a highlight span.
    Avoids matching inside HTML tags (e.g., avoiding altering <span class="match">)
    and inside HTML entities (e.g., "BSP" must not match "&nbsp;").
    """
    if not terms or not text:
        return text

    # Escape terms to be safe in regex
    escaped_terms = [re.escape(term) for term in terms]

    # Create an OR regex pattern
    terms_pattern = "|".join(escaped_terms)

    # We want to match text only OUTSIDE of HTML tags and entities.
    # A standard trick is to match those OR our pattern, and only replace
    # if it's our pattern.
    pattern = re.compile(f"({_SKIP_HTML_PATTERN})|({terms_pattern})", re.IGNORECASE)

    def repl(match):
        # If it matched an HTML tag (Group 1), return it unchanged
        if match.group(1):
            return match.group(1)
        # Otherwise, it matched our term (Group 2), wrap it
        matched_text = match.group(2)
        return f'<span class="search-highlight">{matched_text}</span>'

    return pattern.sub(repl, text)


_TAG_RE = re.compile(r"<[^>]+>")
# Like Anki's strip_html_preserving_media_filenames: an <img> tag's filename
# stays searchable even though the tag itself is stripped.
_IMG_SRC_RE = re.compile(r"<img[^>]+src=[\"']?([^\"'> ]+)[\"']?[^>]*>", re.IGNORECASE)
_HTML_META_CHARS = frozenset("<>&;")
_ENTITY_WINDOW = 35


def _is_outside_html(fl: str, pos: int, tlen: int, has_lt: bool, has_amp: bool) -> bool:
    """True when fl[pos:pos+tlen] sits outside `<...>` tags and `&...;` entities."""
    if has_lt and fl.rfind("<", 0, pos) > fl.rfind(">", 0, pos):
        return False
    if not has_amp:
        return True
    last_amp = fl.rfind("&", max(0, pos - _ENTITY_WINDOW), pos)
    if last_amp == -1:
        return True
    if fl.find(";", last_amp, pos) != -1:
        return True
    return fl.find(";", pos + tlen, pos + tlen + _ENTITY_WINDOW) == -1


def _has_fast_visible_match(fl: str, term: str, has_lt: bool, has_amp: bool) -> bool:
    """Fast O(1)-ish check: True if `term` appears visibly without full HTML stripping."""
    pos = fl.find(term)
    if pos == -1:
        return False
    tlen = len(term)
    if _is_outside_html(fl, pos, tlen, has_lt, has_amp):
        return True
    if has_lt:
        # One jump past the enclosing tag's '>' handles leading <div>/<span> wrappers.
        close_gt = fl.find(">", pos + tlen)
        if close_gt != -1:
            pos2 = fl.find(term, close_gt + 1)
            if pos2 != -1 and _is_outside_html(fl, pos2, tlen, has_lt, has_amp):
                return True
    return False


def _strip_tags_and_unescape(field_text: str, fl: str, has_lt: bool, has_amp: bool) -> str:
    """Strip HTML tags (preserving img src filenames) and decode entities."""
    s = field_text
    if has_lt:
        if "<img" in fl:
            s = _IMG_SRC_RE.sub(r" \1 ", s)
        s = _TAG_RE.sub("", s)
    if has_amp and "&" in s:
        s = html.unescape(s)
    return s.lower()


def _field_has_real_match(
    field_text: str,
    lowered: tuple[str, ...],
    plain: tuple[str, ...],
    all_alnum_ascii: bool,
) -> bool:
    has_lt = "<" in field_text
    has_amp = "&" in field_text
    fl = field_text.lower()
    if not has_lt and not has_amp:
        return any(term in fl for term in lowered)

    for term in plain:
        if _has_fast_visible_match(fl, term, has_lt, has_amp):
            return True

    if all_alnum_ascii:
        # Operate on already-lowercased text and fast-strip &nbsp; in C; only
        # fall back to full html.unescape if other entities could match or decode.
        s = fl
        if has_lt:
            if "<img" in s:
                s = _IMG_SRC_RE.sub(r" \1 ", s)
            s = _TAG_RE.sub("", s)
        if has_amp and "&" in s:
            if "&nbsp;" in s:
                s = s.replace("&nbsp;", "\xa0")
            if "&" in s and ("&#" in s or any(term in s for term in lowered)):
                s = _strip_tags_and_unescape(field_text, fl, has_lt, has_amp)
        return any(term in s for term in lowered)

    visible = _strip_tags_and_unescape(field_text, fl, has_lt, has_amp)
    return any(term in visible for term in lowered)


def make_real_match_checker(terms: list[str]) -> Callable[[str], bool]:
    """Compile a reusable predicate over raw U+001F-joined Anki note `flds`."""
    lowered = tuple(term.lower() for term in terms)
    plain = tuple(term for term in lowered if not any(c in _HTML_META_CHARS for c in term))
    all_alnum_ascii = all(term.isascii() and term.isalnum() for term in lowered)

    def _matches(raw_flds: str) -> bool:
        for field_text in raw_flds.split("\x1f"):
            if _field_has_real_match(field_text, lowered, plain, all_alnum_ascii):
                return True
        return False

    return _matches


def note_has_real_match(field_texts: list[str], terms: list[str]) -> bool:
    """
    True if any term appears in the *visible* text of any field.

    Anki's unqualified search is a raw SQL LIKE over the stored field HTML —
    tags, attributes, and entities included (rslib sqlwriter.rs,
    write_unqualified) — so searching "BSP" false-positives on "&nbsp;".
    Here we match against *visible* text instead: tags stripped, entities
    decoded. Media filenames are kept searchable (like Anki's field:value
    stripper, strip_html_preserving_media_filenames), so "bsp" still finds
    <img src="bsp.jpg">. Conservative by design: a note is only "unmatched"
    when none of the terms appear anywhere visibly.
    """
    lowered = tuple(term.lower() for term in terms)
    plain = tuple(term for term in lowered if not any(c in _HTML_META_CHARS for c in term))
    all_alnum_ascii = all(term.isascii() and term.isalnum() for term in lowered)
    return any(
        _field_has_real_match(field_text, lowered, plain, all_alnum_ascii)
        for field_text in field_texts
    )
