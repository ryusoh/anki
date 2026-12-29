from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from enhance_main_window import web_assets


@pytest.mark.parametrize(
    "path", ["css/overview.css", "js/deckbrowser.js", "js/vendor/jquery.min.js"]
)
def test_bundled_navigation_asset_can_be_reused(path):
    request = SimpleNamespace(path=path)
    response = SimpleNamespace(status_code=200, headers={})
    serve = Mock(return_value=response)
    assert web_assets.serve_asset(request, serve) is response
    serve.assert_called_once_with(request)
    assert response.headers == {"Cache-Control": "private, max-age=300"}


@pytest.mark.parametrize(
    "path, status, headers",
    [
        ("js/deckbrowser.js", 404, {}),
        ("css/overview.css", 200, {"Cache-Control": "no-store"}),
        ("js/reviewer.js", 200, {}),
        ("sveltekit/index.html", 200, {}),
        ("_addons/other/js/webview.js", 200, {}),
    ],
)
def test_other_responses_keep_ankis_cache_policy(path, status, headers):
    response = SimpleNamespace(status_code=status, headers=headers.copy())
    assert web_assets.serve_asset(SimpleNamespace(path=path), lambda req: response) is response
    assert response.headers == headers
