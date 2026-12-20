import json
from unittest.mock import MagicMock, patch

import auto_itaigi.utils
from auto_itaigi.utils import (
    download_audio,
    fetch_chhoetaigi_entry,
    fetch_itaigi_json,
    fetch_moedict_entry,
    media_filename,
    parse_itaigi_json,
    save_audio_to_media,
)


def test_parse_itaigi_json_fallback_loop():
    data = {
        "其他建議": [
            {"文本資料": "no match 1"},
            {"文本資料": "no match 2"},
        ]
    }
    assert parse_itaigi_json(json.dumps(data), "query") is None


def test_save_audio_to_media_none():
    with patch("auto_itaigi.utils.download_audio", return_value=None):
        assert save_audio_to_media("tailo") is None


def test_fetch_itaigi_json_exception():
    with patch(
        "auto_itaigi.utils.urlopen_with_proxy_fallback", side_effect=Exception("Test Error")
    ):
        assert fetch_itaigi_json("word") == "Error: Test Error"


def test_fetch_chhoetaigi_entry_success():
    auto_itaigi.utils._chhoetaigi_cache = None
    mock_csv = "HoaBun,KipUnicode,HanLoTaibunKip\n你好,liho,你好\n"

    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = mock_csv.encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_chhoetaigi_entry("你好") == ("liho", ["你好"])


def test_fetch_chhoetaigi_entry_exception():
    auto_itaigi.utils._chhoetaigi_cache = None
    with patch(
        "auto_itaigi.utils.urlopen_with_proxy_fallback", side_effect=Exception("Test error")
    ):
        assert fetch_chhoetaigi_entry("你好") is None


def test_fetch_moedict_entry_success():
    data = {
        "h": [
            {"T": "tailo1", "_": "audio123", "d": [{"f": "definition 1"}, {"f": "`definition 2~"}]}
        ]
    }

    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(data).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_moedict_entry("word") == (
            "tailo1",
            ["definition 1", "definition 2"],
            "https://r2-assets.moedict.tw/audio/t/audio123.mp3",
        )


def test_fetch_moedict_entry_empty_h():
    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"h": []}'
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_moedict_entry("word") is None


def test_fetch_moedict_entry_empty_tailo_and_mandarin():
    data = {"h": [{"T": "", "d": []}]}
    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(data).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_moedict_entry("word") is None


def test_download_audio_success_with_fallback():
    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = b"ID3_test_audio"
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert download_audio("tailo", fallback_url="http://fallback.com") == b"ID3_test_audio"
        assert mock_urlopen.call_count == 1


def test_download_audio_failure_continue():
    with patch(
        "auto_itaigi.utils.urlopen_with_proxy_fallback", side_effect=Exception("Test error")
    ) as mock_urlopen:
        assert download_audio("tailo", fallback_url="http://fallback.com") is None
        assert mock_urlopen.call_count == 2


def test_media_filename():
    assert media_filename("laha") == "itaigi_laha.mp3"


def test_fetch_moedict_entry_duplicate_mandarin():
    data = {
        "h": [{"T": "tailo1", "_": "audio123", "d": [{"f": "definition 1"}, {"f": "definition 1"}]}]
    }

    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(data).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_moedict_entry("word") == (
            "tailo1",
            ["definition 1"],
            "https://r2-assets.moedict.tw/audio/t/audio123.mp3",
        )


def test_fetch_chhoetaigi_entry_empty_hoabun():
    auto_itaigi.utils._chhoetaigi_cache = None
    mock_csv = "HoaBun,KipUnicode,HanLoTaibunKip\n,liho,你好\n你好,liho,你好\n"

    with patch("auto_itaigi.utils.urlopen_with_proxy_fallback") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = mock_csv.encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_response

        assert fetch_chhoetaigi_entry("你好") == ("liho", ["你好"])


def test_fetch_chhoetaigi_entry_use_cache():
    auto_itaigi.utils._chhoetaigi_cache = {"你好": ("liho", ["你好"])}
    assert fetch_chhoetaigi_entry("你好") == ("liho", ["你好"])
