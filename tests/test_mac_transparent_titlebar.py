"""Regression tests for mac_transparent_titlebar WindowDragFilter."""

from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock


def _load_addon():
    aqt_mock = MagicMock()
    aqt_mock.gui_hooks.main_window_did_init = []
    mw_mock = MagicMock()
    mw_mock.isActiveWindow.return_value = True
    mw_mock.windowHandle.return_value = MagicMock()
    aqt_mock.mw = None

    qt_core = MagicMock()

    class _BaseQObject:
        def __init__(self, *args, **kwargs) -> None:
            pass

    qt_core.QObject = _BaseQObject
    qt_core.QEvent.Type.MouseButtonPress = 2
    qt_core.Qt.MouseButton.LeftButton = 1

    qt_widgets = MagicMock()
    app_mock = MagicMock()
    qt_widgets.QApplication.instance.return_value = app_mock

    saved = {
        k: sys.modules.get(k)
        for k in (
            "aqt",
            "PyQt6",
            "PyQt6.QtCore",
            "PyQt6.QtWidgets",
            "mac_transparent_titlebar",
        )
    }
    sys.modules["aqt"] = aqt_mock
    sys.modules["PyQt6"] = MagicMock()
    sys.modules["PyQt6.QtCore"] = qt_core
    sys.modules["PyQt6.QtWidgets"] = qt_widgets
    sys.modules.pop("mac_transparent_titlebar", None)

    import mac_transparent_titlebar

    mod = importlib.reload(mac_transparent_titlebar)
    mod.mw = mw_mock
    return mod, mw_mock, qt_core, saved


def _restore(saved: dict) -> None:
    for k, prev in saved.items():
        if prev is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = prev


def _make_press_event(qt_core, mw_mock, x: int, y: int) -> MagicMock:
    ev = MagicMock()
    ev.type.return_value = qt_core.QEvent.Type.MouseButtonPress
    ev.button.return_value = qt_core.Qt.MouseButton.LeftButton
    pos = MagicMock()
    pos.x.return_value = x
    pos.y.return_value = y
    mw_mock.mapFromGlobal.return_value = pos
    return ev


def test_drag_filter_ignores_clicks_in_other_windows() -> None:
    mod, mw_mock, qt_core, saved = _load_addon()
    try:
        filt = mod.WindowDragFilter()
        browser_header = MagicMock()
        browser_window = object()
        browser_header.window.return_value = browser_window
        mw_mock.isActiveWindow.return_value = False

        ev = _make_press_event(qt_core, mw_mock, x=120, y=10)
        assert filt.eventFilter(browser_header, ev) is False
        mw_mock.windowHandle.return_value.startSystemMove.assert_not_called()
    finally:
        _restore(saved)


def test_drag_filter_allows_titlebar_drag_on_main_window() -> None:
    mod, mw_mock, qt_core, saved = _load_addon()
    try:
        filt = mod.WindowDragFilter()
        mw_child = MagicMock()
        mw_child.window.return_value = mw_mock
        mw_mock.isActiveWindow.return_value = True

        ev = _make_press_event(qt_core, mw_mock, x=120, y=10)
        assert filt.eventFilter(mw_child, ev) is False
        mw_mock.windowHandle.return_value.startSystemMove.assert_called_once()
    finally:
        _restore(saved)
