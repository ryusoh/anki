from __future__ import annotations

import re
from typing import Callable

_STRIP_BLOCK_RE = re.compile(r'<(rt|rp|style|script)[^>]*>.*?</\1>', re.IGNORECASE | re.DOTALL)
_STRIP_TAG_RE = re.compile(r'<[^>]+>')
_STRIP_SOUND_RE = re.compile(r'\[sound:[^]]+\]')
_QUERY_PART_RE = re.compile(r'[a-zA-Z0-9_-]+:"(?:[^"\\]|\\.)*"|[^"\s]+|"(?:[^"\\]|\\.)*"')
_FIELD_PART_RE = re.compile(r'^([^:]+):(.*)$')


def strip_html(text: str) -> str:
    """Very basic HTML stripping for scoring purposes."""
    if '<' in text:
        # Strip <rt>, <rp>, <style>, <script> tags and their contents
        text = _STRIP_BLOCK_RE.sub('', text)
        # Remove all other HTML tags
        text = _STRIP_TAG_RE.sub('', text)
    if '[sound:' in text:
        # Remove Anki sound tags
        text = _STRIP_SOUND_RE.sub('', text)
    if '&' in text:
        # Basic entity replacement
        text = (
            text.replace('&nbsp;', ' ')
            .replace('&lt;', '<')
            .replace('&gt;', '>')
            .replace('&amp;', '&')
        )
    return text


def _score_cleaned_text(
    cleaned: str,
    term: str,
    word_re: re.Pattern[str],
    is_single_word: bool | None,
) -> tuple[int, bool | None]:
    if term not in cleaned:
        return 0, is_single_word
    if cleaned == term:
        return 4, is_single_word
    if word_re.search(cleaned):
        return 3, is_single_word
    if is_single_word is None:
        is_single_word = len(cleaned.split()) <= 1
    return (2 if is_single_word else 1), is_single_word


def score_front_match(text: str, term: str) -> int:
    """
    Calculates a ranking score for how well a search term matches the Front field text.
    4: Exact match (case-insensitive)
    3: Word match
    2: Substring match (single word)
    1: Substring match (multiple words)
    0: No match
    """
    term = term.lower().strip()
    if not term:
        return 0

    cleaned = strip_html(text).lower().strip()
    if term not in cleaned:
        return 0
    if cleaned == term:
        return 4
    if re.search(r'\b' + re.escape(term) + r'\b', cleaned):
        return 3
    if len(cleaned.split()) <= 1:
        return 2
    return 1


def make_front_scorer(terms: list[str]) -> Callable[[str], int]:
    """Compile a reusable Front-field scorer that strips HTML once and precompiles regexes."""
    compiled = tuple(
        (clean, re.compile(r'\b' + re.escape(clean) + r'\b'))
        for raw in terms
        if (clean := raw.lower().strip())
    )
    if not compiled:
        return lambda _text: 0

    def _score(raw_text: str) -> int:
        if not raw_text:
            return 0
        cleaned = strip_html(raw_text).lower().strip()
        total = 0
        is_single_word: bool | None = None
        for term, word_re in compiled:
            pts, is_single_word = _score_cleaned_text(cleaned, term, word_re, is_single_word)
            total += pts
        return total

    return _score


def _extract_term_from_field(field: str, value: str) -> str:
    """Helper to extract search terms from a specific field match."""
    if field.lower() not in ("front", "-front"):
        return ""

    term = value
    if term.startswith('"') and term.endswith('"'):
        term = term[1:-1]
    term = term.replace('*', '')
    return term


def _process_query_part(part: str) -> str:
    """Helper to process a non-field query part."""
    if part.upper() == "OR" or (part.startswith('-') and not part == '-'):
        return ""

    if part.startswith('"') and part.endswith('"') and len(part) >= 2:
        return part[1:-1]
    return part.replace('*', '')


def extract_terms(query: str) -> list[str]:
    """
    Extracts the search terms from a query string that we should use for ranking.
    Includes normal terms and terms from Front: field searches.
    """
    if not query:
        return []

    terms = []
    for match in _QUERY_PART_RE.finditer(query):
        part = match.group(0)
        field_match = _FIELD_PART_RE.match(part)

        if field_match:
            term = _extract_term_from_field(*field_match.groups())
            if term:
                terms.append(term)
        else:
            term = _process_query_part(part)
            if term:
                terms.append(term)

    return terms
