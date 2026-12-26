"""Native Win32 clipboard helper with Unicode support and safe snapshot/restore."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
import time
from typing import Dict, List, Optional

from voxflow.core.errors import ClipboardError

logger = logging.getLogger("voxflow.clipboard")

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040

# Preserve common safe memory-backed formats (skip GDI handle formats like CF_BITMAP that aren't HGLOBAL blobs)
_PRESERVABLE_FORMATS: List[int] = [
    CF_UNICODETEXT,
    1,   # CF_TEXT
    7,   # CF_OEMTEXT
    16,  # CF_LOCALE
]

if os.name == "nt":
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32

    _user32.OpenClipboard.argtypes = [wt.HWND]
    _user32.OpenClipboard.restype = wt.BOOL
    _user32.CloseClipboard.restype = wt.BOOL
    _user32.EmptyClipboard.restype = wt.BOOL
    _user32.GetClipboardData.argtypes = [wt.UINT]
    _user32.GetClipboardData.restype = wt.HANDLE
    _user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    _user32.SetClipboardData.restype = wt.HANDLE
    _user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
    _user32.IsClipboardFormatAvailable.restype = wt.BOOL
    _user32.EnumClipboardFormats.argtypes = [wt.UINT]
    _user32.EnumClipboardFormats.restype = wt.UINT
    _user32.RegisterClipboardFormatW.argtypes = [wt.LPCWSTR]
    _user32.RegisterClipboardFormatW.restype = wt.UINT
    _user32.GetClipboardFormatNameW.argtypes = [wt.UINT, wt.LPWSTR, ctypes.c_int]
    _user32.GetClipboardFormatNameW.restype = ctypes.c_int

    _kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wt.HGLOBAL
    _kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    _kernel32.GlobalUnlock.restype = wt.BOOL
    _kernel32.GlobalSize.argtypes = [wt.HGLOBAL]
    _kernel32.GlobalSize.restype = ctypes.c_size_t
    _kernel32.GlobalFree.argtypes = [wt.HGLOBAL]
    _kernel32.GlobalFree.restype = wt.HGLOBAL
    _kernel32.GetLastError.restype = wt.DWORD


def _open_clipboard_retry(retries: int = 12, delay_s: float = 0.025) -> None:
    for _ in range(retries):
        if _user32.OpenClipboard(None):
            return
        time.sleep(delay_s)
    raise ClipboardError("Windows clipboard is currently locked by another application.")


def snapshot_clipboard(max_blob_bytes: int = 8 * 1024 * 1024) -> Optional[Dict[int, bytes]]:
    """Snapshot text/HTML/RTF clipboard formats so we can restore them after pasting."""
    if os.name != "nt":
        return None
    saved: Dict[int, bytes] = {}
    try:
        _open_clipboard_retry(retries=8, delay_s=0.02)
    except ClipboardError:
        return None

    try:
        allowed_formats = set(_PRESERVABLE_FORMATS)
        # Also preserve HTML/RTF formats if present
        fmt = 0
        while True:
            fmt = int(_user32.EnumClipboardFormats(fmt))
            if fmt == 0:
                break
            if fmt in allowed_formats:
                pass
            elif fmt >= 0xC000:
                buf = ctypes.create_unicode_buffer(128)
                if _user32.GetClipboardFormatNameW(fmt, buf, 128):
                    name = buf.value.lower()
                    if name in ("html format", "rich text format", "rich text format without objects"):
                        allowed_formats.add(fmt)
                    else:
                        continue
            else:
                continue

            handle = _user32.GetClipboardData(fmt)
            if not handle:
                continue
            size = int(_kernel32.GlobalSize(handle))
            if size <= 0 or size > max_blob_bytes:
                continue
            ptr = _kernel32.GlobalLock(handle)
            if not ptr:
                continue
            try:
                saved[fmt] = ctypes.string_at(ptr, size)
            finally:
                _kernel32.GlobalUnlock(handle)
        return saved
    except Exception as exc:
        logger.debug("Clipboard snapshot partial/failed: %s", exc)
        return None
    finally:
        _user32.CloseClipboard()


def restore_clipboard(snapshot: Optional[Dict[int, bytes]]) -> bool:
    """Restore previously snapshotted clipboard contents safely."""
    if os.name != "nt" or snapshot is None:
        return False
    try:
        _open_clipboard_retry(retries=10, delay_s=0.025)
    except ClipboardError:
        return False
    try:
        _user32.EmptyClipboard()
        for fmt, raw in snapshot.items():
            if not raw:
                continue
            hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(raw))
            if not hmem:
                continue
            ptr = _kernel32.GlobalLock(hmem)
            if not ptr:
                _kernel32.GlobalFree(hmem)
                continue
            ctypes.memmove(ptr, raw, len(raw))
            _kernel32.GlobalUnlock(hmem)
            if not _user32.SetClipboardData(fmt, hmem):
                _kernel32.GlobalFree(hmem)
        return True
    except Exception as exc:
        logger.debug("Clipboard restore failed: %s", exc)
        return False
    finally:
        _user32.CloseClipboard()


def set_clipboard_text(text: str) -> None:
    """Write UTF-16 Unicode text (including emoji & multiline) to Windows clipboard."""
    if os.name != "nt":
        raise ClipboardError("Native clipboard API is only supported on Windows.")
    # Normalize CRLF for classic Windows controls (Notepad, Word, Win32 Edit)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    encoded = (normalized + "\x00").encode("utf-16-le")

    _open_clipboard_retry()
    try:
        if not _user32.EmptyClipboard():
            raise ClipboardError("Failed to clear Windows clipboard.")
        hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            raise ClipboardError("Out of memory allocating clipboard buffer.")
        ptr = _kernel32.GlobalLock(hmem)
        if not ptr:
            _kernel32.GlobalFree(hmem)
            raise ClipboardError("Failed to lock clipboard memory buffer.")
        ctypes.memmove(ptr, encoded, len(encoded))
        _kernel32.GlobalUnlock(hmem)
        if not _user32.SetClipboardData(CF_UNICODETEXT, hmem):
            err = int(_kernel32.GetLastError())
            _kernel32.GlobalFree(hmem)
            raise ClipboardError(f"Failed to write Unicode text to clipboard (Win32 error {err}).")
    finally:
        _user32.CloseClipboard()


def get_clipboard_text() -> str:
    """Read current Unicode text from Windows clipboard (empty string if none)."""
    if os.name != "nt":
        return ""
    if not _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return ""
    try:
        _open_clipboard_retry(retries=8, delay_s=0.02)
    except ClipboardError:
        return ""
    try:
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()
