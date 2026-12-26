"""Capture and safely verify/restore the target Windows application context."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
from dataclasses import dataclass

logger = logging.getLogger("voxflow.target")

if os.name == "nt":
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.IsWindow.argtypes = [wt.HWND]
    _user32.IsWindow.restype = wt.BOOL
    _user32.IsWindowVisible.argtypes = [wt.HWND]
    _user32.IsWindowVisible.restype = wt.BOOL
    _user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wt.DWORD
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.SetForegroundWindow.restype = wt.BOOL
    _user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    _user32.AttachThreadInput.restype = wt.BOOL
    _kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _kernel32.OpenProcess.restype = wt.HANDLE
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.LPWSTR,
        ctypes.POINTER(wt.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
    _kernel32.GetCurrentThreadId.restype = wt.DWORD


@dataclass(frozen=True)
class TargetContext:
    """Snapshot of the active window where dictation was triggered."""

    hwnd: int
    pid: int
    process_name: str
    window_title: str

    @property
    def display_name(self) -> str:
        if self.process_name and self.window_title:
            title = self.window_title
            if len(title) > 45:
                title = title[:42] + "..."
            return f"{self.process_name} — {title}"
        return self.process_name or self.window_title or "Unknown window"


def _get_process_name(pid: int) -> str:
    if os.name != "nt" or not pid:
        return ""
    handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf_len = wt.DWORD(512)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return os.path.basename(buf.value)
    except Exception:
        pass
    finally:
        _kernel32.CloseHandle(handle)
    return ""


def _get_window_title(hwnd: int) -> str:
    if os.name != "nt" or not hwnd:
        return ""
    length = int(_user32.GetWindowTextLengthW(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def capture_foreground_context() -> TargetContext:
    """Capture the currently focused Windows application window."""
    if os.name != "nt":
        return TargetContext(hwnd=0, pid=0, process_name="", window_title="")
    hwnd = int(_user32.GetForegroundWindow() or 0)
    if not hwnd:
        return TargetContext(hwnd=0, pid=0, process_name="", window_title="")
    pid_val = wt.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
    pid = int(pid_val.value)
    return TargetContext(
        hwnd=hwnd,
        pid=pid,
        process_name=_get_process_name(pid),
        window_title=_get_window_title(hwnd),
    )


def is_window_alive(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    return bool(_user32.IsWindow(hwnd) and _user32.IsWindowVisible(hwnd))


def get_current_foreground_hwnd() -> int:
    if os.name != "nt":
        return 0
    return int(_user32.GetForegroundWindow() or 0)


def is_same_window_focused(target: TargetContext) -> bool:
    if not target.hwnd:
        return False
    return get_current_foreground_hwnd() == target.hwnd


def restore_focus_if_needed(target: TargetContext) -> bool:
    """Attempt to refocus target.hwnd only if it is alive and not currently focused."""
    if os.name != "nt" or not target.hwnd:
        return False
    if not is_window_alive(target.hwnd):
        return False
    cur_hwnd = get_current_foreground_hwnd()
    if cur_hwnd == target.hwnd:
        return True

    # Try gentle SetForegroundWindow first
    if _user32.SetForegroundWindow(target.hwnd):
        return True

    # AttachThreadInput fallback when Windows blocks background focus changes
    try:
        cur_tid = _kernel32.GetCurrentThreadId()
        fg_tid = _user32.GetWindowThreadProcessId(cur_hwnd, None) if cur_hwnd else 0
        tgt_tid = _user32.GetWindowThreadProcessId(target.hwnd, None)
        attached_fg = False
        attached_tgt = False
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(_user32.AttachThreadInput(cur_tid, fg_tid, True))
        if tgt_tid and tgt_tid != cur_tid:
            attached_tgt = bool(_user32.AttachThreadInput(cur_tid, tgt_tid, True))
        try:
            ok = bool(_user32.SetForegroundWindow(target.hwnd))
            return ok or get_current_foreground_hwnd() == target.hwnd
        finally:
            if attached_tgt:
                _user32.AttachThreadInput(cur_tid, tgt_tid, False)
            if attached_fg:
                _user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception as exc:
        logger.debug("Focus restore error: %s", exc)
        return False

