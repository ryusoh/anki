"""Compare resident memory of Anki and its main renderer around a cleanup."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Any, Callable

from aqt import utils  # type: ignore


class _TaskInfo(ctypes.Structure):
    # macOS sys/proc_info.h, struct proc_taskinfo
    _fields_ = [
        ("virtual", ctypes.c_uint64),
        ("resident", ctypes.c_uint64),
        ("times", ctypes.c_uint64 * 4),
        ("counters", ctypes.c_int32 * 12),
    ]


class _ProcessMemoryCounters(ctypes.Structure):
    # Windows psapi.h, PROCESS_MEMORY_COUNTERS
    _fields_ = [
        ("size", ctypes.c_uint32),
        ("faults", ctypes.c_uint32),
        ("peak", ctypes.c_size_t),
        ("working_set", ctypes.c_size_t),
        ("quotas_and_pagefile", ctypes.c_size_t * 6),
    ]


def _working_set(kernel: Any, pid: int) -> int:
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise OSError("Could not open process")
    try:
        info = _ProcessMemoryCounters()
        info.size = ctypes.sizeof(info)
        if not kernel.K32GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(info), info.size
        ):
            raise OSError("Process memory unavailable")
        return info.working_set
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def resident_bytes(pid: int) -> int:
    if sys.platform == "darwin":
        info = _TaskInfo()
        read = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidinfo
        read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        read.restype = ctypes.c_int
        size = ctypes.sizeof(info)
        if read(pid, 4, 0, ctypes.byref(info), size) != size:  # PROC_PIDTASKINFO
            raise OSError("Process memory unavailable")
        return info.resident
    if sys.platform == "linux":
        pages = Path(f"/proc/{pid}/statm").read_text().split()[1]
        return int(pages) * os.sysconf("SC_PAGE_SIZE")
    if sys.platform == "win32":
        return _working_set(ctypes.windll.kernel32, pid)
    raise OSError("No resident memory counter")


def snapshot(mw: Any) -> tuple[int, int] | None:
    try:
        renderer = mw.web.page().renderProcessPid()
        if not isinstance(renderer, int) or renderer <= 0:
            return None
        pids = dict.fromkeys((os.getpid(), renderer))
        sizes = [resident_bytes(pid) for pid in pids]
        return (renderer, sum(sizes)) if all(sizes) else None
    except (AttributeError, IndexError, OSError, RuntimeError, ValueError, ctypes.ArgumentError):
        return None


def message(before: tuple[int, int] | None, after: tuple[int, int] | None) -> str:
    if before is None or after is None or before[0] != after[0]:
        return "同期後のメモリ使用量を比較できませんでした"
    delta = before[1] - after[1]
    if not delta:
        return "同期後のメモリ使用量に変化はありません"
    mib = abs(delta) / (1024 * 1024)
    amount = f"約 {mib:,.1f} MiB" if mib >= 0.1 else "0.1 MiB 未満"
    change = "減少" if delta > 0 else "増加"
    return f"同期後のメモリ使用量　{amount} {change}"


class MemoryReport:
    def __init__(self, mw: Any, current: Callable[[], bool]) -> None:
        self._mw = mw
        self._current = current
        self._before = snapshot(mw)

    def finished(self) -> None:
        # Let Qt process the helper's deleteLater() before sampling again.
        self._mw.progress.single_shot(250, self._measure)

    def _measure(self) -> None:
        if not self._current():
            return
        text = message(self._before, snapshot(self._mw))

        def show() -> None:
            if self._current():
                utils.tooltip(text, period=3500, parent=self._mw)

        # Anki replaces the current tooltip. Let existing sync messages finish.
        timer = getattr(utils, "_tooltipTimer", None)
        try:
            delay = timer.remainingTime() if timer is not None else 0
        except RuntimeError:
            delay = 0
        if isinstance(delay, int) and delay > 0:
            self._mw.progress.single_shot(delay + 100, show)
        else:
            show()
