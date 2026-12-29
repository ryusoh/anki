"""Recognize files that have no media payload, independent of the installed codecs."""

from __future__ import annotations

import re

# Shortest fixed headers, before any image pixels, audio frames or video packets.
_HEADERS = (
    (b"\x89PNG\r\n\x1a\n", 33),
    (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00", 20),
    (b"\xff\xd8", 2),
    (b"GIF87a", 13),
    (b"GIF89a", 13),
    (b"ID3", 10),
    (b"OggS", 27),
    (b"fLaC", 4),
)
_ERROR = re.compile(
    rb"(?:(?:4|5)\d\d[ :\t]+)?(?:not found|forbidden|access denied|bad gateway|"
    rb"too many requests|service unavailable|internal server error|"
    rb"(?:[a-z]+ )?request (?:is |has )?expired)[.!]?",
    re.IGNORECASE,
)
# Only plain messages and single-message responses qualify. Embedded data is retained.
_WRAPPERS = (
    re.compile(rb'\[\s*"([^"]+)"\s*\]'),
    re.compile(rb'\{\s*"(?:error|message|msg)"\s*:\s*"([^"]+)"\s*\}', re.IGNORECASE),
    re.compile(
        rb"(?:<!doctype html>\s*)?<html>\s*<body>\s*(?:<h1>)?([^<]+)(?:</h1>)?\s*</body>\s*</html>",
        re.IGNORECASE,
    ),
)


def damage(data: bytes) -> str | None:
    """Return a reason only for confirmed failures. Unknown formats stay in place."""
    if not data:
        return "空のファイル"
    if not data.strip(b"\x00"):
        return "全バイトがゼロ"
    if any(len(data) <= size and data.startswith(prefix) for prefix, size in _HEADERS):
        return "ヘッダーのみ"
    if data.startswith(b"RIFF"):
        if data[8:] in (b"WAVE", b"WEBP", b"AVI "):
            return "ヘッダーのみ"
        if data[8:20] == b"WAVEfmt \x10\x00\x00\x00" and data[36:] == b"data\x00\x00\x00\x00":
            return "ヘッダーのみ"

    message = data.strip()
    for pattern in _WRAPPERS:
        if match := pattern.fullmatch(message):
            message = match[1].strip()
            break
    if _ERROR.fullmatch(message):
        return "ダウンロードエラー"
    return None
