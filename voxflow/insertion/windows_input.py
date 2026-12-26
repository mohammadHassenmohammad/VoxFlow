"""Native Win32 SendInput keyboard injector (Ctrl+V paste and direct Unicode typing)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from typing import List

from voxflow.core.errors import InsertionError

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_EXTENDEDKEY = 0x0001

VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_MENU = 0x12
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_SHIFT = 0x10
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_RETURN = 0x0D
VK_V = 0x56

if os.name == "nt":
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wt.WORD),
            ("wScan", wt.WORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wt.LONG),
            ("dy", wt.LONG),
            ("mouseData", wt.DWORD),
            ("dwFlags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wt.DWORD),
            ("wParamL", wt.WORD),
            ("wParamH", wt.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("ki", KEYBDINPUT),
            ("mi", MOUSEINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [
            ("type", wt.DWORD),
            ("u", _INPUT_UNION),
        ]

    _user32 = ctypes.windll.user32
    _user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _user32.SendInput.restype = wt.UINT
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short


def _vk_input(vk: int, flags: int = 0) -> "INPUT":
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    return inp


def _unicode_input(code_unit: int, key_up: bool = False) -> "INPUT":
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if key_up else 0)
    inp.ki = KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=flags, time=0, dwExtraInfo=0)
    return inp


def _send_inputs(items: List["INPUT"]) -> None:
    if not items:
        return
    arr = (INPUT * len(items))(*items)
    sent = int(_user32.SendInput(len(items), arr, ctypes.sizeof(INPUT)))
    if sent == 0:
        raise InsertionError(
            "Windows blocked simulated keyboard input.",
            "This can happen if the target app runs as Administrator while VoxFlow runs as a standard user.",
        )


def release_held_modifiers() -> None:
    """Release any modifier keys that are still physically down after releasing the hotkey.

    Prevents sending Ctrl+Alt+V (Paste Special) instead of clean Ctrl+V.
    """
    if os.name != "nt":
        return
    events: List[INPUT] = []
    for vk, ext in (
        (VK_LMENU, False),
        (VK_RMENU, True),
        (VK_LSHIFT, False),
        (VK_RSHIFT, False),
        (VK_LWIN, True),
        (VK_RWIN, True),
        (VK_LCONTROL, False),
        (VK_RCONTROL, True),
    ):
        if _user32.GetAsyncKeyState(vk) & 0x8000:
            flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if ext else 0)
            events.append(_vk_input(vk, flags))
    if events:
        _send_inputs(events)
        time.sleep(0.025)


def send_ctrl_v() -> None:
    """Inject a clean Ctrl+V keystroke."""
    if os.name != "nt":
        raise InsertionError("SendInput is only supported on Windows.")
    release_held_modifiers()
    events = [
        _vk_input(VK_CONTROL, 0),
        _vk_input(VK_V, 0),
        _vk_input(VK_V, KEYEVENTF_KEYUP),
        _vk_input(VK_CONTROL, KEYEVENTF_KEYUP),
    ]
    _send_inputs(events)


def send_unicode_text(text: str, chunk_size: int = 32) -> None:
    """Type Unicode text directly via KEYEVENTF_UNICODE (handles emoji surrogate pairs & newlines)."""
    if os.name != "nt":
        raise InsertionError("SendInput is only supported on Windows.")
    release_held_modifiers()
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    batch: List[INPUT] = []
    for ch in normalized:
        if ch == "\n":
            batch.append(_vk_input(VK_RETURN, 0))
            batch.append(_vk_input(VK_RETURN, KEYEVENTF_KEYUP))
        else:
            # Encode as UTF-16LE so BMP chars are 1 unit and emojis/astral chars are surrogate pairs
            encoded = ch.encode("utf-16-le")
            for i in range(0, len(encoded), 2):
                unit = int.from_bytes(encoded[i : i + 2], "little")
                batch.append(_unicode_input(unit, False))
                batch.append(_unicode_input(unit, True))

        if len(batch) >= chunk_size * 2:
            _send_inputs(batch)
            batch.clear()
            time.sleep(0.006)

    if batch:
        _send_inputs(batch)
