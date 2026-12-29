from __future__ import annotations

import pytest

from broken_media_cleanup.references import remove_references


def test_remove_only_deleted_references_without_reserializing_html():
    before = '<div class=word>語&nbsp;<br></div> [sound:bad.mp3]\n'
    image = """<IMG alt='a > b' SRC = "bad%20photo.jpg" style="width: 10px;">"""
    after = '<div>[sound:good.mp3][sound:bad.mp3]</div>'
    assert remove_references(before + image + after, {"bad.mp3", "bad photo.jpg"}) == (
        '<div class=word>語&nbsp;<br></div> \n<div>[sound:good.mp3]</div>'
    )


@pytest.mark.parametrize(
    ("original", "name", "expected"),
    [
        ("[sound:bad.mp3][sound:bad.mp3]", "bad.mp3", ""),
        ("[sound:a &amp; b.wav]", "a & b.wav", ""),
        ('<img src="a&amp;b.jpg">', "a&b.jpg", ""),
        ("<img src='か\u3099.png' />", "が.png", ""),
        ("<img src=photo.jpg>", "photo.jpg", ""),
        ('<img src="a%2520b.jpg">', "a%20b.jpg", ""),
        ('<audio controls src="clip.ogg"></audio>', "clip.ogg", ""),
        ('<video src="clip.mp4">fallback</video>', "clip.mp4", "<video>fallback</video>"),
        (
            '<audio><source src="bad.wav"><source src="ok.wav"></audio>',
            "bad.wav",
            '<audio><source src="ok.wav"></audio>',
        ),
        ('<object data="clip.mov">fallback</object>', "clip.mov", "<object>fallback</object>"),
        (
            '<video poster="bad.png" src="ok.mp4"></video>',
            "bad.png",
            '<video src="ok.mp4"></video>',
        ),
    ],
)
def test_media_forms(original, name, expected):
    assert remove_references(original, {name}) == expected
    assert remove_references(expected, {name}) == expected


@pytest.mark.parametrize(
    "original",
    [
        'pic.jpg [sound:other.mp3] [sound:some-bad.mp3]',
        '<img src="https://example.com/pic.jpg"><img src="/pic.jpg">',
        '<img src="data:image/png;base64,..."><img src="pic.jpg.bak">',
        '<img data-src="pic.jpg" src="good.jpg">',
        '<img alt=" src=pic.jpg " src="good.jpg">',
        '<a href="pic.jpg" title="[sound:bad.mp3]">link</a>',
        '<!-- <img src="pic.jpg"> [sound:bad.mp3] -->',
        '<script>let example = "[sound:bad.mp3]";</script>',
        '<style>/* [sound:bad.mp3] */</style>',
        '<img src="PIC.JPG"> &lt;img src="pic.jpg"&gt;',
        '[sound:bad.mp3 [sound:good.mp3]',
        '<img src="pic.jpg" src="good.jpg">',
    ],
)
def test_unrelated_markup_and_partial_names_stay_byte_identical(original):
    assert remove_references(original, {"pic.jpg", "bad.mp3"}) == original
