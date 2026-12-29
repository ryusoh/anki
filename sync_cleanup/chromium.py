"""Request one V8 garbage collection in the main Anki WebView."""

from __future__ import annotations

import logging
from typing import Any, Callable

import aqt  # type: ignore

logger = logging.getLogger(__name__)

# This script belongs exclusively to the temporary, windowless DevTools page.
# Stop its frontend before it initializes the debugger or other panels.
_COLLECT = """
(() => {
    if (location.protocol !== "devtools:") return;
    window.stop();
    if (!globalThis.DevToolsAPI || !globalThis.InspectorFrontendHost?.sendMessageToBackend) {
        window.close();
        return;
    }
    DevToolsAPI.dispatchMessage = data => {
        const reply = typeof data === "string" ? JSON.parse(data) : data;
        if (reply.id === 1) window.close();
    };
    InspectorFrontendHost.sendMessageToBackend(JSON.stringify({
        id: 1, method: "HeapProfiler.collectGarbage", params: {}
    }));
})();
"""


class ChromiumCleanup:
    def __init__(self) -> None:
        self._target: Any = None
        self._tools: Any = None

    def collect(self, mw: Any, finished: Callable[[], None] | None = None) -> bool:
        """Return whether a helper will notify the caller when it finishes."""
        if self._tools is not None or mw.state not in ("review", "overview", "deckBrowser"):
            return False
        try:
            page = mw.web.page()
            if not mw.web.isVisible() or page.isLoading() or page.devToolsPage() is not None:
                return False

            qt = aqt.qt
            script = qt.QWebEngineScript()
            script.setInjectionPoint(qt.QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(qt.QWebEngineScript.ScriptWorldId.MainWorld)
            script.setSourceCode(_COLLECT)
            tools = self._tools = qt.QWebEnginePage(mw)
            self._target = page
            tools.scripts().insert(script)

            def finish() -> None:
                if self._tools is tools:
                    self.cancel()
                    if finished is not None:
                        finished()

            tools.windowCloseRequested.connect(finish)
            qt.QTimer.singleShot(3000, finish)
            page.setDevToolsPage(tools)
            return True
        except Exception:
            self.cancel()
            logger.debug("Chromium garbage collection unavailable", exc_info=True)
            return False

    def cancel(self) -> None:
        page, tools = self._target, self._tools
        self._target = self._tools = None
        if tools is None:
            return
        try:
            if page.devToolsPage() is tools:
                page.setDevToolsPage(None)
        except RuntimeError:
            pass  # Qt already destroyed the target.
        try:
            tools.deleteLater()
        except RuntimeError:
            pass  # The parent window already destroyed the temporary page.
