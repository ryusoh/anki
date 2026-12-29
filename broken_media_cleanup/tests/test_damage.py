from __future__ import annotations

import pytest

from broken_media_cleanup.damage import damage


@pytest.mark.parametrize(
    "content",
    [
        b"",
        bytes(1024),
        b'["Audio request is expired."]',
        b'{"error":"Too Many Requests"}',
        b"404 Not Found\r\n",
        b"<html><body><h1>502 Bad Gateway</h1></body></html>",
        b"\x89PNG\r\n\x1a\n",
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00",
        b"GIF89a",
        b"RIFF\x24\x00\x00\x00WAVE",
        b"ID3\x04\x00\x00\x00\x00\x00\x00",
        b"fLaC",
        b"OggS",
    ],
)
def test_definite_failures(content):
    assert damage(content)


@pytest.mark.parametrize(
    "content",
    [
        b"\x00" * 100 + b"\x01",
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00some recoverable data",
        b"ID3\x04\x00\x00\x00\x00\x00\x00\xff\xfb\x90\x64",
        b"\xff\xfb\x90\x64",
        b"<svg><text>404 Not Found</text></svg>",
        b'<html>404 Not Found<img src="data:image/png;base64,iVBOR..."></html>',
        b"<!doctype html><title>Study material</title>",
        b"unknown format",
        b'{"error": "404", "audio": "encoded audio"}',
        b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff"
        b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;",
    ],
)
def test_preserves_uncertain_or_usable_content(content):
    assert damage(content) is None


def test_empty_wave_has_no_samples_but_silence_is_valid():
    header = (
        b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00"
        b"\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00"
        b"\x02\x00\x10\x00data\x00\x00\x00\x00"
    )
    assert damage(header)
    silence = b"RIFF\x28\x00\x00\x00" + header[8:-4] + b"\x04\x00\x00\x00" + bytes(4)
    assert damage(silence) is None
