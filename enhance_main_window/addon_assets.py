"""Reuse versioned add-on scripts in the deck browser and overview."""

from pathlib import Path

from anki.hooks import wrap
from aqt import appVersion, gui_hooks, mediasrv, mw

_ROOT = Path(__file__).parent.parent
_SCRIPTS = (
    "animated_glass_background/web/glass_effect.js",
    "background_cpu_governor/web/governor.js",
    "review_heatmap/web/d3.min.js",
    "review_heatmap/web/anki-review-heatmap.js",
)


def _version(path: str) -> str:
    try:
        info = (_ROOT / path).stat()
    except OSError:
        return ""
    return f"emw={info.st_mtime_ns}-{info.st_ctime_ns}-{info.st_size}"


def version_scripts(content, context):
    if type(context).__name__ == "DeckBrowserBottomBar":
        context = getattr(context, "deck_browser", None)
    elif type(context).__name__ == "OverviewBottomBar":
        context = getattr(context, "overview", None)
    if context is None or (
        context is not getattr(mw, "deckBrowser", None)
        and context is not getattr(mw, "overview", None)
    ):
        return
    for path in _SCRIPTS:
        url = f"/_addons/{path}"
        source = f'src="{url}"'
        if url not in content.js and source not in content.body:
            continue
        version = _version(path)
        if version:
            tagged = f"{url}?{version}"
            if url in content.js:
                content.js[:] = [tagged if item == url else item for item in content.js]
            if source in content.body:
                content.body = content.body.replace(source, f'src="{tagged}"')


def serve_script(request, _old):
    """Keep Anki's export checks and its original policy for unversioned URLs."""
    response = _old(request)
    if (
        request.path in _SCRIPTS
        and response.status_code in (200, 304)
        and response.headers.get("Cache-Control") == "no-cache, max-age=0"
        and mediasrv.request.method == "GET"
        and mediasrv.request.path == f"/_addons/{request.path}"
        and mediasrv.request.query_string
        and mediasrv.request.query_string == _version(request.path).encode()
    ):
        response.headers["Cache-Control"] = "private, max-age=300"
    return response


if appVersion == "25.02.5":
    _serve = getattr(mediasrv, "_handle_local_file_request", None)
    if getattr(_serve, "__module__", None) == "aqt.mediasrv" and not hasattr(_serve, "__wrapped__"):
        mediasrv._handle_local_file_request = wrap(_serve, serve_script, "around")
        gui_hooks.webview_will_set_content.append(version_scripts)
