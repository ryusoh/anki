from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import Mock

import aqt
import pytest

from sync_cleanup import memory
from sync_cleanup.cleanup import SyncCleanup


@pytest.fixture
def sync_report(monkeypatch):
    mw = Mock()
    mw.state = "review"
    page = mw.web.page.return_value
    page.isLoading.return_value = False
    page.devToolsPage.return_value = None
    page.renderProcessPid.return_value = 42
    qt = Mock()
    monkeypatch.setattr(aqt, "qt", qt)
    monkeypatch.setattr(memory, "utils", SimpleNamespace(tooltip=Mock(), _tooltipTimer=None))
    cleanup = SyncCleanup()
    cleanup.profile_opened(auto_sync=False)
    cleanup.sync_started()
    cleanup.sync_finished(mw)
    return cleanup, mw, qt


def test_pending_cleanup_uses_the_current_report_class(sync_report, monkeypatch):
    cleanup, mw, qt = sync_report
    report = Mock()
    monkeypatch.setattr(memory, "MemoryReport", report)
    mw.progress.single_shot.call_args.args[1]()
    report.assert_called_once()
    assert report.call_args.args[0] is mw


def test_shows_net_reduction_after_python_and_chromium_finish(sync_report, monkeypatch):
    _, mw, qt = sync_report
    readings = Mock(side_effect=[100 << 20, 80 << 20, 102 << 20, 65 << 20])
    monkeypatch.setattr(memory, "resident_bytes", readings)

    def collect():
        assert readings.call_count == 2

    mw.garbage_collect_now.side_effect = collect
    mw.progress.single_shot.call_args.args[1]()
    memory.utils.tooltip.assert_not_called()
    assert readings.call_count == 2

    qt.QWebEnginePage.return_value.windowCloseRequested.connect.call_args.args[0]()
    memory.utils.tooltip.assert_not_called()
    delay, report = mw.progress.single_shot.call_args.args
    assert delay > 0
    report()
    memory.utils.tooltip.assert_called_once()
    message = memory.utils.tooltip.call_args.args[0]
    assert "13.0 MiB" in message and "減少" in message
    assert [c.args[0] for c in readings.call_args_list] == [os.getpid(), 42] * 2


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ((42, 11 << 20), "1.0 MiB 増加"),
        ((42, 10 << 20), "変化はありません"),
        ((42, (10 << 20) - 4096), "0.1 MiB 未満"),
        ((43, 9 << 20), "比較できません"),
        (None, "比較できません"),
    ],
)
def test_report_distinguishes_growth_tiny_changes_and_missing_samples(after, expected):
    assert expected in memory.message((42, 10 << 20), after)


@pytest.mark.parametrize("event", ["sync", "profile", "unload"])
def test_stale_measurements_do_not_show(sync_report, monkeypatch, event):
    cleanup, mw, _ = sync_report
    mw.web.isVisible.return_value = False
    sample = Mock(return_value=(42, 4096))
    monkeypatch.setattr(memory, "snapshot", sample)
    mw.progress.single_shot.call_args.args[1]()
    measure = mw.progress.single_shot.call_args.args[1]
    if event == "sync":
        cleanup.sync_started()
    elif event == "profile":
        cleanup.profile_closed()
        cleanup.profile_opened(auto_sync=False)
    else:
        mw.col = None
    measure()
    sample.assert_called_once_with(mw)
    memory.utils.tooltip.assert_not_called()


@pytest.mark.parametrize("cancel", [False, True])
def test_capture_result_before_waiting_for_another_tooltip(sync_report, monkeypatch, cancel):
    cleanup, mw, qt = sync_report
    samples = Mock(side_effect=[(42, 15 << 20), (42, 12 << 20)])
    monkeypatch.setattr(memory, "snapshot", samples)
    timer = Mock()
    timer.remainingTime.return_value = 1200
    memory.utils._tooltipTimer = timer
    mw.progress.single_shot.call_args.args[1]()
    qt.QTimer.singleShot.call_args.args[1]()  # Helper times out.
    mw.progress.single_shot.call_args.args[1]()
    assert samples.call_count == 2
    memory.utils.tooltip.assert_not_called()
    delay, show = mw.progress.single_shot.call_args.args
    assert delay >= 1200
    if cancel:
        cleanup.sync_started()
    show()
    if cancel:
        memory.utils.tooltip.assert_not_called()
    else:
        assert "3.0 MiB" in memory.utils.tooltip.call_args.args[0]


def test_unavailable_sample_does_not_interrupt_cleanup(sync_report, monkeypatch):
    _, mw, qt = sync_report
    monkeypatch.setattr(memory, "resident_bytes", Mock(side_effect=OSError))
    mw.progress.single_shot.call_args.args[1]()
    mw.garbage_collect_now.assert_called_once_with()
    qt.QWebEnginePage.return_value.windowCloseRequested.connect.call_args.args[0]()
    mw.progress.single_shot.call_args.args[1]()
    assert "比較できません" in memory.utils.tooltip.call_args.args[0]


def test_current_process_is_counted_once(monkeypatch):
    mw = Mock()
    mw.web.page.return_value.renderProcessPid.return_value = os.getpid()
    read = Mock(return_value=100)
    monkeypatch.setattr(memory, "resident_bytes", read)
    assert memory.snapshot(mw) == (os.getpid(), 100)
    read.assert_called_once_with(os.getpid())


def test_process_memory_counter():
    assert memory.resident_bytes(os.getpid()) > 0


def test_windows_read_failure_closes_the_process_handle():
    kernel = Mock()
    kernel.OpenProcess.return_value = 123
    kernel.K32GetProcessMemoryInfo.return_value = False
    with pytest.raises(OSError):
        memory._working_set(kernel, 18)
    assert kernel.CloseHandle.call_args.args[0].value == 123


def test_zero_renderer_sample_does_not_count_as_freed_memory(monkeypatch):
    mw = Mock()
    mw.web.page.return_value.renderProcessPid.return_value = os.getpid() + 1
    monkeypatch.setattr(memory, "resident_bytes", Mock(side_effect=[10 << 20, 0]))
    assert memory.snapshot(mw) is None
