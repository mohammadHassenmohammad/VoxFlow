"""Native Win32 low-level global keyboard hook for reliable hotkeys & hold-to-talk.

Uses a dedicated Win32 message-pump thread (0% CPU while idle, zero polling).
Handles:
  - Press AND release events for Hold-to-Talk.
  - Exact modifier state tracking (Ctrl, Alt, Shift, Win) including left/right keys.
  - Debounced single-trigger activation (prevents OS key-repeat double recordings).
  - Contextual Cancel key interception (only active when VoxFlow is recording).
  - Clean pause mode while the user is binding/testing a new shortcut in Settings.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
import threading
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Set

from voxflow.core.constants import ACTION_CANCEL
from voxflow.shortcuts.conflict_detector import ParsedShortcut, parse_shortcut

logger = logging.getLogger("voxflow.hotkeys")

# Win32 constants
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10

VK_LCONTROL, VK_RCONTROL, VK_CONTROL = 0xA2, 0xA3, 0x11
VK_LMENU, VK_RMENU, VK_MENU = 0xA4, 0xA5, 0x12
VK_LSHIFT, VK_RSHIFT, VK_SHIFT = 0xA0, 0xA1, 0x10
VK_LWIN, VK_RWIN = 0x5B, 0x5C

MOD_VK_TO_NAME: Dict[int, str] = {
    VK_LCONTROL: "Ctrl",
    VK_RCONTROL: "Ctrl",
    VK_CONTROL: "Ctrl",
    VK_LMENU: "Alt",
    VK_RMENU: "Alt",
    VK_MENU: "Alt",
    VK_LSHIFT: "Shift",
    VK_RSHIFT: "Shift",
    VK_SHIFT: "Shift",
    VK_LWIN: "Win",
    VK_RWIN: "Win",
}

if os.name == "nt":
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    LRESULT = ctypes.c_ssize_t

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wt.DWORD),
            ("scanCode", wt.DWORD),
            ("flags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)

    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
    user32.SetWindowsHookExW.restype = wt.HHOOK
    user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
    user32.UnhookWindowsHookEx.restype = wt.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    user32.GetMessageW.restype = wt.BOOL
    user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.PostThreadMessageW.restype = wt.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    kernel32.GetCurrentThreadId.restype = wt.DWORD


@dataclass
class _RegisteredAction:
    action: str
    shortcut: ParsedShortcut
    suppress_key: bool


class GlobalHotkeyListener:
    """Low-level Windows keyboard hook running on a dedicated idle-sleeping thread."""

    def __init__(
        self,
        on_action_press: Callable[[str], None],
        on_action_release: Callable[[str], None],
        is_recording_provider: Callable[[], bool] | None = None,
    ) -> None:
        self._on_press = on_action_press
        self._on_release = on_action_release
        self._is_recording = is_recording_provider or (lambda: False)

        self._lock = threading.RLock()
        self._actions: Dict[str, _RegisteredAction] = {}
        self._active_actions: Set[str] = set()
        self._pressed_mods: Set[str] = set()
        self._paused = False
        self._test_callback: Optional[Callable[[str, bool], None]] = None

        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._hook_handle = None
        self._hook_proc_ref = None  # prevent GC!
        self._started_event = threading.Event()
        self._running = False

    def set_shortcuts(self, shortcuts: Dict[str, str]) -> None:
        """Replace the active shortcut bindings atomically."""
        new_map: Dict[str, _RegisteredAction] = {}
        for action, combo in shortcuts.items():
            if not combo:
                continue
            parsed = parse_shortcut(combo)
            if not parsed:
                continue
            # Suppress Escape only conditionally while recording; suppress others when matched
            suppress = True
            new_map[action] = _RegisteredAction(
                action=action,
                shortcut=parsed,
                suppress_key=suppress,
            )
        with self._lock:
            # Preserve currently held actions whose shortcut binding is unchanged
            # so reloading settings mid-keypress NEVER drops the key-release event!
            kept_active = {
                act
                for act in self._active_actions
                if act in new_map and act in self._actions and new_map[act].shortcut.display == self._actions[act].shortcut.display
            }
            changed = (
                set(new_map.keys()) != set(self._actions.keys())
                or any(new_map[k].shortcut.display != self._actions[k].shortcut.display for k in new_map)
            )
            self._actions = new_map
            self._active_actions = kept_active
        if changed:
            logger.info("Updated %d global shortcut bindings.", len(new_map))

    def set_paused(self, paused: bool) -> None:
        """Pause/resume firing actions (used while user edits shortcuts in UI)."""
        with self._lock:
            self._paused = paused
            if paused:
                self._active_actions.clear()

    def set_test_callback(self, cb: Optional[Callable[[str, bool], None]]) -> None:
        """Optionally receive (combo_text, is_down) notifications during shortcut testing."""
        with self._lock:
            self._test_callback = cb

    def start(self) -> bool:
        """Install the WH_KEYBOARD_LL hook and start its message loop thread."""
        if os.name != "nt":
            logger.warning("Global Windows hotkeys are only supported on Windows.")
            return False
        if self._running:
            return True
        self._started_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop,
            name="VoxFlowHotkeyHook",
            daemon=True,
        )
        self._thread.start()
        self._started_event.wait(timeout=2.0)
        return self._hook_handle is not None

    def stop(self) -> None:
        """Cleanly remove the hook and exit the message loop thread."""
        if not self._running:
            return
        self._running = False
        if os.name == "nt" and self._thread_id:
            try:
                user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._thread_id = 0
        self._hook_handle = None
        self._hook_proc_ref = None
        logger.info("Global hotkey listener stopped.")

    def _sync_modifier_state(self) -> Set[str]:
        """Query true async modifier state to prevent stuck modifiers after UAC/sleep."""
        mods: Set[str] = set()
        if (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000) or (
            user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000
        ) or (user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000):
            mods.add("Ctrl")
        if (user32.GetAsyncKeyState(VK_MENU) & 0x8000) or (
            user32.GetAsyncKeyState(VK_LMENU) & 0x8000
        ) or (user32.GetAsyncKeyState(VK_RMENU) & 0x8000):
            mods.add("Alt")
        if (user32.GetAsyncKeyState(VK_SHIFT) & 0x8000) or (
            user32.GetAsyncKeyState(VK_LSHIFT) & 0x8000
        ) or (user32.GetAsyncKeyState(VK_RSHIFT) & 0x8000):
            mods.add("Shift")
        if (user32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (
            user32.GetAsyncKeyState(VK_RWIN) & 0x8000
        ):
            mods.add("Win")
        return mods

    def _dispatch_async(self, fn: Callable[[str], None], action: str) -> None:
        """Dispatch callbacks outside the WH_KEYBOARD_LL hook to avoid Windows hook timeout."""
        threading.Thread(
            target=self._safe_call,
            args=(fn, action),
            name=f"VoxFlowHotkeyDispatch-{action}",
            daemon=True,
        ).start()

    @staticmethod
    def _safe_call(fn: Callable[[str], None], action: str) -> None:
        try:
            fn(action)
        except Exception as exc:
            logger.error("Hotkey callback error for '%s': %s", action, exc)

    def _hook_callback(self, n_code: int, w_param: int, l_param: int) -> int:
        if n_code >= 0:
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            # Ignore injected keys (e.g., our own SendInput calls!)
            if not (kb.flags & LLKHF_INJECTED):
                vk = int(kb.vkCode)
                is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                is_up = w_param in (WM_KEYUP, WM_SYSKEYUP)
                mod_name = MOD_VK_TO_NAME.get(vk)

                if mod_name:
                    with self._lock:
                        if is_down:
                            self._pressed_mods.add(mod_name)
                        elif is_up:
                            self._pressed_mods.discard(mod_name)
                            # Releasing a required modifier releases any active Hold-to-Talk action
                            to_release = [
                                act
                                for act in list(self._active_actions)
                                if act in self._actions and mod_name in self._actions[act].shortcut.modifiers
                            ]
                            for act in to_release:
                                self._active_actions.discard(act)
                                self._dispatch_async(self._on_release, act)
                elif is_down or is_up:
                    current_mods = self._sync_modifier_state()
                    with self._lock:
                        self._pressed_mods = set(current_mods)
                        paused = self._paused
                        test_cb = self._test_callback
                        actions_snapshot = list(self._actions.values())

                    if test_cb is not None and is_down:
                        # Notify test UI asynchronously
                        from voxflow.shortcuts.conflict_detector import VK_TO_KEY_NAME, format_shortcut

                        kname = VK_TO_KEY_NAME.get(vk, f"VK_{vk:#x}")
                        combo = format_shortcut(current_mods, kname)
                        threading.Thread(
                            target=test_cb, args=(combo, True), daemon=True
                        ).start()

                    if not paused:
                        if is_down:
                            for reg in actions_snapshot:
                                sc = reg.shortcut
                                if vk == sc.vk and set(sc.modifiers) == current_mods:
                                    # Cancel key only intercepts when actually recording!
                                    if reg.action == ACTION_CANCEL and not self._is_recording():
                                        continue
                                    with self._lock:
                                        if reg.action in self._active_actions:
                                            # Key auto-repeat while held: suppress without re-firing
                                            return 1 if reg.suppress_key else user32.CallNextHookEx(
                                                self._hook_handle, n_code, w_param, l_param
                                            )
                                        self._active_actions.add(reg.action)
                                    self._dispatch_async(self._on_press, reg.action)
                                    if reg.suppress_key:
                                        return 1
                        elif is_up:
                            with self._lock:
                                to_release = [
                                    reg.action
                                    for reg in actions_snapshot
                                    if reg.action in self._active_actions and vk == reg.shortcut.vk
                                ]
                                for act in to_release:
                                    self._active_actions.discard(act)
                            if to_release:
                                for act in to_release:
                                    self._dispatch_async(self._on_release, act)
                                return 1

        return user32.CallNextHookEx(self._hook_handle, n_code, w_param, l_param)

    def _run_loop(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook_proc_ref = HOOKPROC(self._hook_callback)
        # hMod = NULL works reliably for WH_KEYBOARD_LL on modern Windows
        self._hook_handle = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL,
            self._hook_proc_ref,
            None,
            0,
        )
        if not self._hook_handle:
            err = ctypes.get_last_error()
            logger.error("Failed to install WH_KEYBOARD_LL hook (error=%s).", err)
            self._started_event.set()
            return

        logger.info("Global WH_KEYBOARD_LL hook installed on thread %d.", self._thread_id)
        self._started_event.set()

        msg = wt.MSG()
        while self._running:
            res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if res <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._hook_handle:
            try:
                user32.UnhookWindowsHookEx(self._hook_handle)
            except Exception:
                pass
            self._hook_handle = None

