"""Ultra-lightweight wake-on-key background daemon (~18 MB RAM, 0% CPU).

Imports ONLY Python standard library + ctypes (NO PySide6, NO NumPy, NO sounddevice,
NO Faster-Whisper, NO CTranslate2, NO ONNX Runtime!).

Responsibilities:
  1. Show a native Win32 system tray icon with right-click menu.
  2. Run a native Win32 WH_KEYBOARD_LL hook on an idle-sleeping GetMessageW thread.
  3. On hotkey press, capture the active target HWND/PID immediately and spawn the
     short-lived `VoxFlow.exe --dictate` worker.
  4. On hotkey release (Hold mode) or second press (Toggle mode) or Cancel (Esc),
     signal the worker's named Win32 event. The worker finishes and EXITS completely,
     returning 100% of its audio/Whisper/Qt RAM straight back to Windows.
  5. Open the full PySide6 UI only on explicit user click; closing the UI frees 100% of UI RAM.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import logging
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Dict, Optional

from voxflow.core.constants import (
    ACTION_CANCEL,
    ACTION_OPEN_APP,
    ACTION_OPEN_SETTINGS,
    ACTION_REPROCESS,
    ACTION_START,
    ACTION_STOP,
    ACTION_TOGGLE,
    APP_TITLE,
    DEFAULT_SHORTCUTS,
    RECORDING_MODE_HOLD,
)
from voxflow.core.ipc import (
    CANCEL_EVENT_NAME,
    COPYDATA_OVERLAY_STATE,
    COPYDATASTRUCT,
    DAEMON_MUTEX_NAME,
    DAEMON_WINDOW_CLASS,
    STOP_EVENT_NAME,
    WM_APP_OVERLAY_HIDE,
    WM_APP_OVERLAY_LEVEL,
    WM_APP_QUIT_DAEMON,
    WM_APP_RELOAD_SHORTCUTS,
    WM_APP_START_TOGGLE,
    WM_COPYDATA,
    WORKER_MUTEX_NAME,
    acquire_mutex,
    close_handle,
    create_manual_event,
    is_mutex_held,
    reset_event,
    signal_event,
    spawn_self,
    trim_process_working_set,
)
from voxflow.core.logging_config import setup_logging
from voxflow.core.paths import get_db_path
from voxflow.shortcuts.global_hotkeys import GlobalHotkeyListener
from voxflow.ui.native_overlay import NativeOverlay

logger = logging.getLogger("voxflow.daemon")

# Win32 tray & window constants
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_APPLICATION = 32512

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080
TPM_RIGHTBUTTON = 0x0002

CMD_OPEN = 1001
CMD_DICTATE = 1002
CMD_SETTINGS = 1003
CMD_REPROCESS = 1004
CMD_EXIT = 1005


def _load_daemon_config() -> tuple[Dict[str, str], str, bool]:
    """Read shortcuts, recording_mode, and overlay_enabled via stdlib sqlite3 (zero extra deps)."""
    shortcuts = dict(DEFAULT_SHORTCUTS)
    rec_mode = RECORDING_MODE_HOLD
    overlay_enabled = True
    db_path = get_db_path()
    if not db_path.exists():
        return (shortcuts, rec_mode, overlay_enabled)
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            row = conn.execute("SELECT value_json FROM settings WHERE key = 'shortcuts'").fetchone()
            if row and row[0]:
                loaded = json.loads(row[0])
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        shortcuts[str(k)] = str(v or "")
            row2 = conn.execute("SELECT value_json FROM settings WHERE key = 'recording_mode'").fetchone()
            if row2 and row2[0]:
                val = json.loads(row2[0])
                if isinstance(val, str):
                    rec_mode = val
            row3 = conn.execute("SELECT value_json FROM settings WHERE key = 'overlay_enabled'").fetchone()
            if row3 and row3[0]:
                overlay_enabled = bool(json.loads(row3[0]))
        finally:
            conn.close()
    except Exception as exc:
        logger.debug("Could not read settings from DB: %s", exc)
    return (shortcuts, rec_mode, overlay_enabled)


def _find_icon_path() -> Optional[Path]:
    """Locate voxflow.ico in frozen bundle or source tree."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "assets" / "icons" / "voxflow.ico")
        candidates.append(Path(sys.executable).parent / "_internal" / "assets" / "icons" / "voxflow.ico")
        candidates.append(Path(sys.executable).parent / "assets" / "icons" / "voxflow.ico")
    else:
        root = Path(__file__).resolve().parents[2]
        candidates.append(root / "assets" / "icons" / "voxflow.ico")
    for p in candidates:
        if p.exists():
            return p
    return None


def _capture_foreground_hwnd_pid() -> tuple[int, int]:
    """Capture active target window HWND and PID using pure Win32 ctypes."""
    if os.name != "nt":
        return (0, 0)
    u32 = ctypes.windll.user32
    hwnd = int(u32.GetForegroundWindow() or 0)
    pid = wt.DWORD(0)
    if hwnd:
        u32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
    return (hwnd, int(pid.value))


class WakeDaemon:
    """Tiny pure-Win32 tray + global hotkey listener that wakes workers on demand."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._shortcuts, self._recording_mode, self._overlay_enabled = _load_daemon_config()
        self._worker_proc = None
        self._hold_active = False
        self._hwnd = 0
        self._icon_handle = None
        self._overlay = NativeOverlay()
        self._stop_evt = create_manual_event(STOP_EVENT_NAME, False)
        self._cancel_evt = create_manual_event(CANCEL_EVENT_NAME, False)

        self._hotkeys = GlobalHotkeyListener(
            on_action_press=self._on_action_press,
            on_action_release=self._on_action_release,
            is_recording_provider=self._is_worker_active,
        )
        self._hotkeys.set_shortcuts(self._shortcuts)

    def _is_worker_active(self) -> bool:
        with self._lock:
            if self._worker_proc is not None and self._worker_proc.poll() is None:
                return True
        return is_mutex_held(WORKER_MUTEX_NAME)

    def _post_ui_overlay(self, state: str, title: str = "", detail: str = "", auto_hide_ms: int = 0) -> None:
        """Show/update overlay safely on the daemon's Win32 message thread."""
        if not self._hwnd:
            return
        if state == "hide":
            ctypes.windll.user32.PostMessageW(wt.HWND(self._hwnd), WM_APP_OVERLAY_HIDE, 0, 0)
            return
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
        ctypes.windll.user32.SendMessageW(wt.HWND(self._hwnd), WM_COPYDATA, 0, ctypes.byref(cds))

    def reload_config(self) -> None:
        shortcuts, rec_mode, overlay_enabled = _load_daemon_config()
        with self._lock:
            self._shortcuts = shortcuts
            self._recording_mode = rec_mode
            self._overlay_enabled = overlay_enabled
        self._hotkeys.set_shortcuts(shortcuts)
        logger.info("Daemon reloaded config (mode=%s, overlay=%s).", rec_mode, overlay_enabled)

    def _spawn_dictate_worker(self, trigger_mode: str) -> None:
        with self._lock:
            if self._is_worker_active():
                return
            hwnd, pid = _capture_foreground_hwnd_pid()
            reset_event(self._stop_evt)
            reset_event(self._cancel_evt)
            # Show instant anti-aliased pill right away while the mic warms up
            if self._overlay_enabled:
                self._post_ui_overlay("processing", "Starting")
            hold_combo = self._shortcuts.get(ACTION_START, "") if trigger_mode == "hold" else ""
            proc = spawn_self([
                "--dictate",
                "--hwnd", str(hwnd),
                "--pid", str(pid),
                "--mode", trigger_mode,
                "--shortcut", hold_combo,
            ])
            self._worker_proc = proc
            logger.info("Woke dictation worker (mode=%s, hwnd=%d, pid=%d).", trigger_mode, hwnd, pid)
            if proc is not None:
                # Watchdog: guarantees the pill can NEVER stay stuck if the worker exits unexpectedly
                threading.Thread(target=self._watch_worker, args=(proc,), daemon=True).start()

    def _watch_worker(self, proc) -> None:
        try:
            rc = proc.wait()
        except Exception:
            return
        with self._lock:
            still_current = self._worker_proc is proc
            if still_current:
                self._worker_proc = None
                self._hold_active = False
        if still_current and self._overlay._state in ("recording", "processing"):
            # Failsafe: if worker exited without updating pill to success/error/hide, never leave pill stuck!
            self._post_ui_overlay("hide")
        if still_current and rc != 0:
            logger.debug("Worker exited with code %s.", rc)

    def _on_action_press(self, action: str) -> None:
        # NEVER call reload_config()/set_shortcuts() here — that previously wiped _active_actions mid-hold!
        # Settings reload only when the UI sends WM_APP_RELOAD_SHORTCUTS.
        if action == ACTION_OPEN_APP:
            spawn_self(["--ui"])
        elif action == ACTION_OPEN_SETTINGS:
            spawn_self(["--ui", "--tab", "8"])
        elif action == ACTION_REPROCESS:
            spawn_self(["--reprocess-last"])
        elif action == ACTION_CANCEL:
            if self._is_worker_active():
                self._post_ui_overlay("hide")
                signal_event(self._cancel_evt or CANCEL_EVENT_NAME)
                self._hold_active = False
        elif action == ACTION_STOP:
            if self._is_worker_active():
                self._post_ui_overlay("processing", "Transcribing")
                signal_event(self._stop_evt or STOP_EVENT_NAME)
                self._hold_active = False
        elif action == ACTION_TOGGLE:
            if self._is_worker_active():
                self._post_ui_overlay("processing", "Transcribing")
                signal_event(self._stop_evt or STOP_EVENT_NAME)
                self._hold_active = False
            else:
                self._hold_active = False
                self._spawn_dictate_worker("toggle")
        elif action == ACTION_START:
            if self._is_worker_active():
                # Failsafe: pressing the hotkey while a worker is active stops it cleanly (never gets stuck!)
                self._hold_active = False
                self._post_ui_overlay("processing", "Transcribing")
                signal_event(self._stop_evt or STOP_EVENT_NAME)
            elif self._recording_mode == RECORDING_MODE_HOLD:
                self._hold_active = True
                self._spawn_dictate_worker("hold")
            else:
                self._spawn_dictate_worker("toggle")

    def _on_action_release(self, action: str) -> None:
        if action == ACTION_START and self._recording_mode == RECORDING_MODE_HOLD and self._hold_active:
            self._hold_active = False
            self._post_ui_overlay("processing", "Transcribing")
            signal_event(self._stop_evt or STOP_EVENT_NAME)
            logger.info("Hold hotkey released -> signaled worker stop.")

    def run(self) -> int:
        if os.name != "nt":
            logger.error("WakeDaemon is Windows-only.")
            return 1

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        shell32 = ctypes.windll.shell32

        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wt.UINT),
                ("style", wt.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE),
                ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR),
                ("hIconSm", wt.HICON),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wt.DWORD),
                ("hWnd", wt.HWND),
                ("uID", wt.UINT),
                ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT),
                ("hIcon", wt.HICON),
                ("szTip", wt.WCHAR * 128),
            ]

        user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = wt.HWND
        user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
        user32.LoadImageW.restype = wt.HANDLE
        user32.LoadIconW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wt.HICON
        user32.TrackPopupMenu.argtypes = [
            wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p
        ]
        user32.TrackPopupMenu.restype = wt.BOOL
        kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wt.HINSTANCE
        shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wt.BOOL

        hinst = kernel32.GetModuleHandleW(None)
        nid_ref: list[NOTIFYICONDATAW] = []

        def _show_menu(hwnd: int) -> None:
            menu = user32.CreatePopupMenu()
            active = self._is_worker_active()
            user32.AppendMenuW(menu, MF_STRING, CMD_OPEN, "Open VoxFlow")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(
                menu,
                MF_STRING,
                CMD_DICTATE,
                "Stop Dictation" if active else "Start Dictation",
            )
            user32.AppendMenuW(menu, MF_STRING, CMD_REPROCESS, "Reprocess Last Transcription")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_SETTINGS, "Settings")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "Exit VoxFlow")

            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(wt.HWND(hwnd))
            cmd = int(
                user32.TrackPopupMenu(
                    menu,
                    TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                    pt.x,
                    pt.y,
                    0,
                    wt.HWND(hwnd),
                    None,
                )
            )
            user32.DestroyMenu(menu)
            if cmd == CMD_OPEN:
                spawn_self(["--ui"])
            elif cmd == CMD_DICTATE:
                if self._is_worker_active():
                    signal_event(self._stop_evt or STOP_EVENT_NAME)
                else:
                    self._spawn_dictate_worker("toggle")
            elif cmd == CMD_REPROCESS:
                spawn_self(["--reprocess-last"])
            elif cmd == CMD_SETTINGS:
                spawn_self(["--ui", "--tab", "8"])
            elif cmd == CMD_EXIT:
                user32.DestroyWindow(wt.HWND(hwnd))

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TRAYICON:
                ev = lparam & 0xFFFF
                if ev == WM_LBUTTONDBLCLK:
                    spawn_self(["--ui"])
                    return 0
                if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    _show_menu(hwnd)
                    return 0
            elif msg == WM_APP_RELOAD_SHORTCUTS:
                self.reload_config()
                return 0
            elif msg == WM_APP_OVERLAY_LEVEL:
                if self._overlay_enabled:
                    self._overlay.update_level(int(wparam), int(lparam))
                return 0
            elif msg == WM_APP_OVERLAY_HIDE:
                self._overlay.hide()
                return 0
            elif msg == WM_COPYDATA and lparam:
                try:
                    cds = ctypes.cast(lparam, ctypes.POINTER(COPYDATASTRUCT)).contents
                    if cds.dwData == COPYDATA_OVERLAY_STATE and cds.cbData > 0 and cds.lpData:
                        raw = ctypes.string_at(cds.lpData, cds.cbData)
                        data = json.loads(raw.decode("utf-8"))
                        st = str(data.get("state", "hide"))
                        if st == "hide" or not self._overlay_enabled:
                            self._overlay.hide()
                        else:
                            self._overlay.show_state(
                                state=st,
                                title=str(data.get("title", "")),
                                detail=str(data.get("detail", "")),
                                auto_hide_ms=int(data.get("auto_hide_ms", 0)),
                            )
                        return 1
                except Exception as exc:
                    logger.debug("WM_COPYDATA overlay error: %s", exc)
                return 0
            elif msg == WM_APP_START_TOGGLE:
                self._on_action_press(ACTION_TOGGLE)
                return 0
            elif msg == WM_APP_QUIT_DAEMON:
                user32.DestroyWindow(wt.HWND(hwnd))
                return 0
            elif msg == WM_DESTROY:
                self._overlay.destroy()
                if nid_ref:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid_ref[0]))
                user32.PostQuitMessage(0)
                return 0
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        wndproc_cb = WNDPROC(_wnd_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wndproc_cb
        wc.hInstance = hinst
        wc.lpszClassName = DAEMON_WINDOW_CLASS
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = int(
            user32.CreateWindowExW(
                0, DAEMON_WINDOW_CLASS, "VoxFlow Daemon", 0,
                0, 0, 0, 0, None, None, hinst, None,
            )
        )
        self._hwnd = hwnd
        # Pre-create hidden layered pill so first hotkey press displays in <10 ms!
        self._overlay.create()

        icon_path = _find_icon_path()
        hicon = None
        if icon_path is not None:
            hicon = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        if not hicon:
            hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
        self._icon_handle = hicon

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = wt.HWND(hwnd)
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = wt.HICON(hicon)
        sc = self._shortcuts.get(ACTION_START) or "Ctrl+Alt+Space"
        nid.szTip = f"{APP_TITLE} (Sleep Mode • Press {sc})"[:127]
        nid_ref.append(nid)
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        if not self._hotkeys.start():
            logger.warning("Daemon failed to install WH_KEYBOARD_LL hook.")

        # Trim initial pages so idle footprint is minimal
        trim_process_working_set()
        logger.info("VoxFlow wake daemon ready (sleeping at 0% CPU until hotkey press).")

        msg = wt.MSG()
        while True:
            res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if res <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self._hotkeys.stop()
        close_handle(self._stop_evt)
        close_handle(self._cancel_evt)
        logger.info("VoxFlow wake daemon exited cleanly.")
        return 0


def run_daemon() -> int:
    setup_logging()
    mutex = acquire_mutex(DAEMON_MUTEX_NAME)
    if mutex is None:
        logger.info("VoxFlow wake daemon already running.")
        return 0
    try:
        return WakeDaemon().run()
    finally:
        close_handle(mutex)

