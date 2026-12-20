"""Proxy-fallback behaviour for Wiktionary API calls: direct connection
first, one retry through a detected local proxy (Clash/Shadowsocks/Astrill-style
localhost listener), HTTP errors passed through untouched."""

import urllib.request
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest

from auto_wiktionary import proxy_fallback, utils
from auto_wiktionary.proxy_fallback import urlopen_with_proxy_fallback

PROXY = 'http://127.0.0.1:7897'


@pytest.fixture(autouse=True)
def reset_cached_opener():
    proxy_fallback._proxy_opener = None
    yield
    proxy_fallback._proxy_opener = None


def test_direct_success_never_probes():
    response = MagicMock()
    with (
        patch('urllib.request.urlopen', return_value=response),
        patch.object(proxy_fallback, '_detect_local_proxy') as detect,
    ):
        assert urlopen_with_proxy_fallback('req', timeout=5) is response
        detect.assert_not_called()


def test_http_error_passes_through_without_fallback():
    err = HTTPError('url', 404, 'not found', None, None)
    with (
        patch('urllib.request.urlopen', side_effect=err),
        patch.object(proxy_fallback, '_detect_local_proxy') as detect,
    ):
        with pytest.raises(HTTPError):
            urlopen_with_proxy_fallback('req', timeout=5)
        detect.assert_not_called()


def test_network_failure_retries_via_local_proxy_and_caches_it():
    response = MagicMock()
    direct_opener = MagicMock()
    direct_opener.open.side_effect = URLError('still offline')
    opener = MagicMock()
    opener.open.return_value = response
    with (
        patch('urllib.request.urlopen', side_effect=URLError('offline')),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy', return_value=PROXY),
        patch('urllib.request.build_opener', return_value=opener) as build,
    ):
        assert urlopen_with_proxy_fallback('req', timeout=5) is response
    proxies = build.call_args[0][0].proxies
    assert proxies == {'http': PROXY, 'https': PROXY}
    assert proxy_fallback._proxy_opener is opener

    # Cached: the next call goes straight through the proxy opener.
    with patch('urllib.request.urlopen', side_effect=AssertionError('dialed direct')):
        assert urlopen_with_proxy_fallback('req2', timeout=5) is response
    assert opener.open.call_count == 2


def test_retry_uses_pristine_request_after_proxy_mutation():
    """A failed attempt through a ProxyHandler mutates the Request in place
    (req.host is rewritten to the dead proxy host, req._tunnel_host keeps the
    real one), so a retry with the same object keeps dialing the dead proxy
    and the stale-proxy healing never kicks in (errno 61 Connection refused
    even though the direct network is fine). Retries must use a pristine
    clone of the original Request."""
    req = urllib.request.Request('https://en.wiktionary.org/wiki/x')

    def dead_proxy(req_obj, timeout=None):
        # what ProxyHandler.proxy_open does to the request before the
        # connection to the dead proxy fails
        req_obj.set_proxy('127.0.0.1:7890', 'http')
        raise URLError(ConnectionRefusedError(61, 'Connection refused'))

    response = MagicMock()
    direct_opener = MagicMock()
    direct_opener.open.return_value = response
    with (
        patch('urllib.request.urlopen', side_effect=dead_proxy),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy') as detect,
    ):
        assert urlopen_with_proxy_fallback(req, timeout=5) is response
        detect.assert_not_called()
    retried = direct_opener.open.call_args[0][0]
    assert retried.host == 'en.wiktionary.org'
    assert getattr(retried, '_tunnel_host', None) is None


def test_stale_cached_system_proxy_heals_via_proxy_free_retry():
    """urlopen's global opener snapshots the system proxy at first use; when
    that proxy later dies (e.g. Astrill OpenWeb switched off or to a tunnel
    mode), every urlopen fails even on a healthy network. The proxy-free
    retry must heal it without probing local ports."""
    response = MagicMock()
    direct_opener = MagicMock()
    direct_opener.open.return_value = response
    with (
        patch('urllib.request.urlopen', side_effect=URLError('stale proxy refused')),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy') as detect,
    ):
        assert urlopen_with_proxy_fallback('req', timeout=5) is response
        detect.assert_not_called()


def test_network_failure_without_proxy_raises_original_error():
    direct_opener = MagicMock()
    direct_opener.open.side_effect = URLError('still offline')
    with (
        patch('urllib.request.urlopen', side_effect=URLError('offline')),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy', return_value=None),
    ):
        with pytest.raises(URLError):
            urlopen_with_proxy_fallback('req', timeout=5)


def test_detect_local_proxy_finds_astrill_openweb_port():
    """Astrill VPN's OpenWeb mode runs a local HTTP proxy on 127.0.0.1:3213;
    the fallback must find it when no Clash-family port is listening."""

    def fake_connect(addr, timeout):
        if addr[1] != 3213:
            raise OSError('closed')
        sock = MagicMock()
        sock.recv.return_value = b'HTTP/1.1 200 Connection Established\r\n\r\n'
        return sock

    with patch('socket.create_connection', side_effect=fake_connect):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:3213'


def test_detect_local_proxy_finds_dynamic_system_or_env_port():
    """Custom port configured in system proxy or HTTP_PROXY env var is dynamically probed."""

    def fake_connect(addr, timeout):
        if addr[1] != 9999:
            raise OSError('closed')
        sock = MagicMock()
        sock.recv.return_value = b'HTTP/1.1 200 Connection Established\r\n\r\n'
        return sock

    with (
        patch('socket.create_connection', side_effect=fake_connect),
        patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:9999'}),
    ):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:9999'


def test_detect_local_proxy_finds_jms_port():
    """JMS proxy listener on 127.0.0.1:19750 is detected when active."""

    def fake_connect(addr, timeout):
        if addr[1] != 19750:
            raise OSError('closed')
        sock = MagicMock()
        sock.recv.return_value = b'HTTP/1.1 200 Connection Established\r\n\r\n'
        return sock

    with patch('socket.create_connection', side_effect=fake_connect):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:19750'


def test_dead_cached_proxy_heals_back_to_direct():
    dead = MagicMock()
    dead.open.side_effect = OSError('proxy gone')
    proxy_fallback._proxy_opener = dead
    response = MagicMock()
    with patch('urllib.request.urlopen', return_value=response):
        assert urlopen_with_proxy_fallback('req', timeout=5) is response
    assert proxy_fallback._proxy_opener is None


def test_fetch_wiktionary_html_falls_back_to_proxy():
    response = MagicMock()
    response.__enter__.return_value = response
    response.read.return_value = b'<p>definition</p>'
    direct_opener = MagicMock()
    direct_opener.open.side_effect = URLError('still offline')
    opener = MagicMock()
    opener.open.return_value = response
    with (
        patch('urllib.request.urlopen', side_effect=URLError('offline')),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy', return_value=PROXY),
        patch('urllib.request.build_opener', return_value=opener),
    ):
        assert utils.fetch_wiktionary_html('word', 'en') == '<p>definition</p>'


def test_detect_local_proxy_oserror_during_probe():
    def fake_connect(addr, timeout):
        sock = MagicMock()
        sock.sendall.side_effect = OSError('write error')
        return sock

    with (
        patch('socket.create_connection', side_effect=fake_connect),
        patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:9999'}),
    ):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:9999'


def test_urlopen_fallback_direct_opener_httperror():
    direct_opener = MagicMock()
    err = HTTPError('url', 404, 'not found', None, None)
    direct_opener.open.side_effect = err

    with (
        patch('urllib.request.urlopen', side_effect=OSError('stale proxy connection')),
        patch.object(proxy_fallback, '_build_direct_opener', return_value=direct_opener),
        patch.object(proxy_fallback, '_detect_local_proxy') as detect,
    ):
        with pytest.raises(HTTPError):
            urlopen_with_proxy_fallback('req', timeout=5)
        detect.assert_not_called()


def test_detect_local_proxy_invalid_url():
    # If the URL parser encounters an invalid format, it shouldn't crash
    # urlparse on raw without scheme adds 'http://', and if the netloc is invalid
    # we want to cover the branch where parsed.hostname or parsed.port is falsy
    with (
        patch('socket.create_connection', side_effect=OSError('closed')),
        patch('urllib.request.getproxies', return_value={'http': 'http://invalid.local'}),
    ):
        assert proxy_fallback._detect_local_proxy() is None


def test_urlopen_fallback_cached_proxy_httperror():
    dead = MagicMock()
    dead.open.side_effect = HTTPError('url', 404, 'not found', None, None)
    proxy_fallback._proxy_opener = dead

    with pytest.raises(HTTPError):
        urlopen_with_proxy_fallback('req', timeout=5)


def test_detect_local_proxy_oserror_during_recv():
    def fake_connect(addr, timeout):
        sock = MagicMock()
        sock.recv.side_effect = OSError('read error')
        return sock

    with (
        patch('socket.create_connection', side_effect=fake_connect),
        patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:9999'}),
    ):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:9999'


def test_detect_local_proxy_recv_success():
    def fake_connect(addr, timeout):
        sock = MagicMock()
        sock.recv.return_value = b'HTTP/1.1 200 OK\r\n'
        return sock

    with (
        patch('socket.create_connection', side_effect=fake_connect),
        patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:9999'}),
    ):
        assert proxy_fallback._detect_local_proxy() == 'http://127.0.0.1:9999'


def test_build_direct_opener():
    opener = proxy_fallback._build_direct_opener()
    assert opener is not None


def test_detect_local_proxy_oserror():
    with (
        patch('urllib.request.getproxies', return_value={}),
        patch('socket.create_connection', side_effect=OSError),
    ):
        assert proxy_fallback._detect_local_proxy([1234]) is None


def test_urlopen_with_proxy_fallback_httperror_direct():
    with patch('urllib.request.urlopen', side_effect=HTTPError('url', 404, 'Not Found', {}, None)):
        with pytest.raises(HTTPError):
            urlopen_with_proxy_fallback('http://example.com')


def test_urlopen_with_proxy_fallback_httperror_proxy():
    proxy_fallback._proxy_opener = MagicMock()
    proxy_fallback._proxy_opener.open.side_effect = HTTPError('url', 404, 'Not Found', {}, None)
    with pytest.raises(HTTPError):
        urlopen_with_proxy_fallback('http://example.com')


def test_detect_local_proxy_oserror_on_sendall():
    with (
        patch('urllib.request.getproxies', return_value={}),
        patch('socket.create_connection') as mock_conn,
    ):
        mock_sock = MagicMock()
        mock_sock.sendall.side_effect = OSError('Test error')
        mock_conn.return_value.__enter__.return_value = mock_sock

        assert proxy_fallback._detect_local_proxy(ports=[1234]) == 'http://127.0.0.1:1234'


def test_detect_local_proxy_http_success():
    with (
        patch('urllib.request.getproxies', return_value={}),
        patch('socket.create_connection') as mock_conn,
    ):
        mock_sock = MagicMock()
        mock_sock.recv.return_value = b'HTTP/1.1 200 OK'
        mock_conn.return_value.__enter__.return_value = mock_sock

        assert proxy_fallback._detect_local_proxy(ports=[1234]) == 'http://127.0.0.1:1234'
