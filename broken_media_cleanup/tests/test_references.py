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


def test_redirect_only_local_media_values_and_preserve_surrounding_html():
    from broken_media_cleanup.references import redirect_references

    field = (
        '<div title="[sound:old.mp3]">[sound:old.mp3][sound:old.mp3] &nbsp;'
        '<IMG alt="old one.png" SRC = \'old%20one.png\'>'
        '<video poster="old one.png"><source src=old.mp3></video>'
        '<object data="old.mp3">fallback</object>'
        '<a href="old.mp3">old.mp3</a><img src="https://site/old.mp3"></div>'
    )
    result, counts = redirect_references(
        field, {"old.mp3": "a & b.mp3", "old one.png": "new pic.png"}
    )
    assert result == (
        '<div title="[sound:old.mp3]">[sound:a &amp; b.mp3][sound:a &amp; b.mp3] &nbsp;'
        '<IMG alt="old one.png" SRC = \'new%20pic.png\'>'
        '<video poster="new%20pic.png"><source src=a%20%26%20b.mp3></video>'
        '<object data="a%20%26%20b.mp3">fallback</object>'
        '<a href="old.mp3">old.mp3</a><img src="https://site/old.mp3"></div>'
    )
    assert counts == {"old.mp3": 4, "old one.png": 2}


def test_redirect_handles_unicode_normalization_entities_and_ambiguous_markup():
    from broken_media_cleanup.references import redirect_references

    field = '[sound:a &amp; b.mp3]<img src="か\u3099.png"><img src="が.png" src="a.png">'
    result, counts = redirect_references(field, {"a & b.mp3": "新.mp3", "が.png": "keep.png"})
    assert result == '[sound:新.mp3]<img src="keep.png"><img src="が.png" src="a.png">'
    assert counts == {"a & b.mp3": 1, "が.png": 1}


def test_keep_first_local_reference_and_preserve_intervening_html(tmp_path):
    from broken_media_cleanup.references import remove_duplicate_references

    for name in ("a & b.mp3", "が 1.png"):
        (tmp_path / name).write_bytes(b"media")
    first = """<div>[sound:a &amp; b.mp3]<IMG alt='a > b' SRC="か\u3099%201.png"></div>"""
    repeated = '<div>語&nbsp;[sound:a & b.mp3]<br><img src="が 1.png">[sound:a &amp; b.mp3]</div>'
    expected = first + "<div>語&nbsp;<br></div>"
    assert remove_duplicate_references(first + repeated, tmp_path) == (expected, 3)
    assert remove_duplicate_references(expected, tmp_path) == (expected, 0)


def test_simple_players_share_a_filename_with_sound_tags(tmp_path):
    from broken_media_cleanup.references import remove_duplicate_references

    for name in ("clip.mp4", "voice.ogg", "object.mov"):
        (tmp_path / name).touch()
    first = (
        '[sound:clip.mp4]<audio controls src="voice.ogg"></audio>'
        '<object data="object.mov"></object>'
    )
    repeat = (
        '<video controls src="clip.mp4"> </video>[sound:voice.ogg]'
        '<object data="object.mov"></object>'
    )
    assert remove_duplicate_references(first + repeat, tmp_path) == (first, 3)


def test_ambiguous_references_and_non_media_content_stay_intact(tmp_path):
    from broken_media_cleanup.references import remove_duplicate_references

    (tmp_path / "a.png").touch()
    (tmp_path / "a.mp4").touch()
    (tmp_path / "_static.png").touch()
    (tmp_path / "link.png").symlink_to(tmp_path / "a.png")
    hidden = (
        '<!-- <img src=a.png> --><script>"[sound:a.mp4]"</script>'
        '<xmp><img src=a.png></xmp><img hidden src=a.png>'
        '<template><img src=a.png></template><b title="[sound:a.mp4]"></b>'
        '<picture><source srcset=b.png><img src=a.png></picture>'
    )
    first = '<img src=a.png>[sound:a.mp4]'
    protected = (
        '<img src=a.png srcset="big.png 2x"><img src=a.png src=b.png>'
        '<video poster=a.png src=a.mp4></video><video src=a.mp4>fallback</video>'
        '<audio><source src=a.mp4></audio><img src=https://site/a.png>'
        '<img src="../a.png"><img src="_static.png"><img src=link.png>'
        '[sound:missing.mp3]<img src=a.png?v=1><img src="data:image/png;base64,AA">'
    )
    field = hidden + first + protected * 2
    assert remove_duplicate_references(field, tmp_path) == (field, 0)
    clozes = '{{c1::<img src=a.png>}} {{c2::<img src=a.png>}}'
    assert remove_duplicate_references(clozes, tmp_path) == (clozes, 0)


@pytest.mark.parametrize(
    "attribute", ["hidden", 'style="display: none"', 'style="color: red; visibility: hidden;"']
)
def test_hidden_ancestors_neither_count_nor_lose_references(tmp_path, attribute):
    from broken_media_cleanup.references import remove_duplicate_references

    (tmp_path / "a.png").touch()
    (tmp_path / "a.mp3").touch()
    visible = '<img src="a.png">[sound:a.mp3]'
    hidden = f'<div {attribute}><div>{visible}</div>{visible}</div>'
    prefix = hidden + '<input hidden>' + visible + hidden
    assert remove_duplicate_references(prefix + visible, tmp_path) == (prefix, 2)
