"""Lightweight pure-stdlib Win32 IPC helpers for the wake-on-key architecture.

ZERO third-party imports so the idle hotkey daemon stays ~18 MB RAM and 0% CPU.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
from typing import List, Optional

DAEMON_MUTEX_NAME = "Local\\VoxFlowDaemonSingleton"
WORKER_MUTEX_NAME = "Local\\VoxFlowWorkerSingleton"
UI_MUTEX_NAME = "Local\\VoxFlowUISingleton"

STOP_EVENT_NAME = "Local\\VoxFlowDictateStopEvent"
CANCEL_EVENT_NAME = "Local\\VoxFlowDictateCancelEvent"

DAEMON_WINDOW_CLASS = "VoxFlowWakeDaemonClass"
WM_APP_RELOAD_SHORTCUTS = 0x8001
WM_APP_QUIT_DAEMON = 0x8002
WM_APP_START_TOGGLE = 0x8003
WM_APP_OVERLAY_LEVEL = 0x8004  # wparam: level_0_100, lparam: elapsed_ms
WM_APP_OVERLAY_HIDE = 0x8005
WM_COPYDATA = 0x004A
COPYDATA_OVERLAY_STATE = 0x564F5801  # 'VOX\x01'

SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
ERROR_ALREADY_EXISTS = 183
CREATE_NO_WINDOW = 0x08000000

if os.name == "nt":
    class COPYDATASTRUCT(ctypes.Structure):
        _fields_ = [
            ("dwData", ctypes.c_size_t),
            ("cbData", wt.DWORD),
            ("lpData", ctypes.c_void_p),
        ]

if os.name == "nt":
    _kernel32 = ctypes.windll.kernel32
    _user32 = ctypes.windll.user32

    _kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    _kernel32.CreateMutexW.restype = wt.HANDLE
    _kernel32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
    _kernel32.OpenMutexW.restype = wt.HANDLE
    _kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
    _kernel32.CreateEventW.restype = wt.HANDLE
    _kernel32.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
    _kernel32.OpenEventW.restype = wt.HANDLE
    _kernel32.SetEvent.argtypes = [wt.HANDLE]
    _kernel32.SetEvent.restype = wt.BOOL
    _kernel32.ResetEvent.argtypes = [wt.HANDLE]
    _kernel32.ResetEvent.restype = wt.BOOL
    _kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    _kernel32.WaitForSingleObject.restype = wt.DWORD
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.GetLastError.restype = wt.DWORD
    _kernel32.GetCurrentProcess.restype = wt.HANDLE
    _kernel32.SetProcessWorkingSetSize.argtypes = [wt.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
    _kernel32.SetProcessWorkingSetSize.restype = wt.BOOL

    _user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    _user32.FindWindowW.restype = wt.HWND
    _user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.PostMessageW.restype = wt.BOOL


def acquire_mutex(name: str) -> Optional[int]:
    """Acquire a named Win32 mutex; returns handle int or None if already held."""
    if os.name != "nt":
        return 1
    handle = _kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if int(_kernel32.GetLastError()) == ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(handle)
        return None
    return int(handle)


def is_mutex_held(name: str) -> bool:
    """Check whether a named Win32 mutex is currently held by a live process."""
    if os.name != "nt":
        return False
    handle = _kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if handle:
        _kernel32.CloseHandle(handle)
        return True
    return False


def close_handle(handle: Optional[int]) -> None:
    if os.name == "nt" and handle:
        try:
            _kernel32.CloseHandle(wt.HANDLE(handle))
        except Exception:
            pass


def create_manual_event(name: str, initial_state: bool = False) -> Optional[int]:
    if os.name != "nt":
        return None
    h = _kernel32.CreateEventW(None, True, initial_state, name)
    return int(h) if h else None


def open_event(name: str) -> Optional[int]:
    if os.name != "nt":
        return None
    h = _kernel32.OpenEventW(SYNCHRONIZE | EVENT_MODIFY_STATE, False, name)
    return int(h) if h else None


def signal_event(handle_or_name: int | str) -> bool:
    if os.name != "nt":
        return False
    if isinstance(handle_or_name, str):
        h = open_event(handle_or_name)
        if not h:
            return False
        try:
            return bool(_kernel32.SetEvent(wt.HANDLE(h)))
        finally:
            close_handle(h)
    return bool(_kernel32.SetEvent(wt.HANDLE(handle_or_name)))


def reset_event(handle: Optional[int]) -> bool:
    if os.name != "nt" or not handle:
        return False
    return bool(_kernel32.ResetEvent(wt.HANDLE(handle)))


def is_event_signaled(handle: Optional[int], timeout_ms: int = 0) -> bool:
    if os.name != "nt" or not handle:
        return False
    res = int(_kernel32.WaitForSingleObject(wt.HANDLE(handle), max(0, int(timeout_ms))))
    return res == WAIT_OBJECT_0


def post_daemon_message(msg: int, wparam: int = 0, lparam: int = 0) -> bool:
    """Send a lightweight message to the running wake daemon (no polling!)."""
    if os.name != "nt":
        return False
    hwnd = _user32.FindWindowW(DAEMON_WINDOW_CLASS, None)
    if not hwnd:
        return False
    return bool(_user32.PostMessageW(hwnd, msg, wparam, lparam))


def send_daemon_overlay_state(state: str, title: str = "", detail: str = "", auto_hide_ms: int = 0) -> bool:
    """Send structured overlay state to the daemon's instant native pill via WM_COPYDATA."""
    if os.name != "nt":
        return False
    import json

    hwnd = _user32.FindWindowW(DAEMON_WINDOW_CLASS, None)
    if not hwnd:
        return False
    payload = json.dumps({
        "state": state,
        "title": title,
        "detail": detail,
        "auto_hide_ms": int(auto_hide_ms),
    }).encode("utf-8")
    buf = ctypes.create_string_buffer(payload, len(payload))
    cds = COPYDATASTRUCT(
        dwData=COPYDATA_OVERLAY_STATE,
        cbData=len(payload),
        lpData=ctypes.cast(buf, ctypes.c_void_p),
    )
    _user32.SendMessageTimeoutW.argtypes = [
        wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)
    ]
    _user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    res = ctypes.c_size_t(0)
    # SMTO_ABORTIFHUNG = 0x0002, 80ms timeout so worker never blocks
    ok = _user32.SendMessageTimeoutW(hwnd, WM_COPYDATA, 0, ctypes.byref(cds), 0x0002, 80, ctypes.byref(res))
    return bool(ok)


def build_self_command(args: List[str]) -> List[str]:
    """Build command line to spawn another VoxFlow mode (dev or frozen EXE)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    exe = sys.executable
    # Prefer pythonw.exe so no console window flashes on Windows
    if exe.lower().endswith("python.exe"):
        pythonw = exe[:-10] + "pythonw.exe"
        if os.path.exists(pythonw):
            exe = pythonw
    script = os.path.abspath(sys.argv[0])
    return [exe, script, *args]


def spawn_self(args: List[str]) -> Optional[subprocess.Popen]:
    """Spawn a detached VoxFlow sibling process with no console flash."""
    cmd = build_self_command(args)
    flags = CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        return subprocess.Popen(
            cmd,
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None


def trim_process_working_set() -> None:
    """Ask Windows to trim unused pages back to the OS standby list immediately."""
    if os.name != "nt":
        return
    try:
        proc = _kernel32.GetCurrentProcess()
        _kernel32.SetProcessWorkingSetSize(proc, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass

