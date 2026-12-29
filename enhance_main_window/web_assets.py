"""Let Qt reuse Anki's bundled scripts and styles across navigation."""

from anki.hooks import wrap
from aqt import appVersion, mediasrv

# The packaged server sends these files without freshness information.
_ASSETS = frozenset(
    {
        "css/webview.css",
        "css/deckbrowser.css",
        "css/overview.css",
        "js/webview.js",
        "js/deckbrowser.js",
        "js/vendor/jquery.min.js",
        "js/vendor/jquery-ui.min.js",
    }
)


def serve_asset(request, _old):
    response = _old(request)
    if (
        request.path in _ASSETS
        and response.status_code == 200
        and "Cache-Control" not in response.headers
    ):
        response.headers["Cache-Control"] = "private, max-age=300"
    return response


if appVersion == "25.02.5":
    _serve = getattr(mediasrv, "_handle_builtin_file_request", None)
    if getattr(_serve, "__module__", None) == "aqt.mediasrv" and not hasattr(_serve, "__wrapped__"):
        mediasrv._handle_builtin_file_request = wrap(_serve, serve_asset, "around")
