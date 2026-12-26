"""Silky-smooth anti-aliased floating dictation pill using built-in Windows GDI+.

Zero Qt / zero third-party dependencies. Uses 32-bit premultiplied per-pixel ARGB
bitmaps rendered with GDI+ SmoothingModeAntiAlias + UpdateLayeredWindow so curves,
borders, drop shadow, and animated waveform bars are razor sharp at any DPI.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import os
from collections import deque
from typing import Deque

# Win32 constants
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x0010

WM_DESTROY = 0x0002
WM_TIMER = 0x0113
WM_LBUTTONDOWN = 0x0201

SPI_GETWORKAREA = 0x0030
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
DIB_RGB_COLORS = 0

TIMER_HIDE_ID = 1
TIMER_ANIM_ID = 2

OVERLAY_CLASS_NAME = "VoxFlowGlassPillClass"

# GDI+ constants
SmoothingModeAntiAlias = 4
TextRenderingHintAntiAliasGridFit = 3
StringAlignmentNear = 0
StringAlignmentCenter = 1
FontStyleRegular = 0
FontStyleSemiBold = 0  # GDI+ uses font family weight; regular Segoe UI Semibold looks crisp
UnitPixel = 2
StringTrimmingEllipsisCharacter = 3


def _argb(a: int, r: int, g: int, b: int) -> int:
    return ((a & 0xFF) << 24) | ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF)


class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", wt.UINT),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", wt.BOOL),
        ("SuppressExternalCodecs", wt.BOOL),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 1)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", wt.BYTE),
        ("BlendFlags", wt.BYTE),
        ("SourceConstantAlpha", wt.BYTE),
        ("AlphaFormat", wt.BYTE),
    ]


class _RECTF(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_float),
        ("Y", ctypes.c_float),
        ("Width", ctypes.c_float),
        ("Height", ctypes.c_float),
    ]


def _add_round_rect(gp, path: ctypes.c_void_p, x: float, y: float, w: float, h: float, r: float) -> None:
    d = max(1.0, min(r * 2.0, w, h))
    gp.GdipAddPathArc(path, ctypes.c_float(x), ctypes.c_float(y), ctypes.c_float(d), ctypes.c_float(d), ctypes.c_float(180), ctypes.c_float(90))
    gp.GdipAddPathArc(path, ctypes.c_float(x + w - d), ctypes.c_float(y), ctypes.c_float(d), ctypes.c_float(d), ctypes.c_float(270), ctypes.c_float(90))
    gp.GdipAddPathArc(path, ctypes.c_float(x + w - d), ctypes.c_float(y + h - d), ctypes.c_float(d), ctypes.c_float(d), ctypes.c_float(0), ctypes.c_float(90))
    gp.GdipAddPathArc(path, ctypes.c_float(x), ctypes.c_float(y + h - d), ctypes.c_float(d), ctypes.c_float(d), ctypes.c_float(90), ctypes.c_float(90))
    gp.GdipClosePathFigure(path)


class NativeOverlay:
    """Anti-aliased per-pixel-alpha floating pill powered by built-in Windows GDI+."""

    def __init__(self) -> None:
        self._hwnd = 0
        self._gp_token = ctypes.c_size_t(0)
        self._gp = None
        self._ready = False
        self._visible = False
        self._state = "idle"
        self._title = "Listening"
        self._detail = ""
        self._elapsed_ms = 0
        self._phase = 0.0
        self._levels: Deque[float] = deque([0.16] * 12, maxlen=12)
        self._wndproc_ref = None
        self._font_family = ctypes.c_void_p()
        self._font_title = ctypes.c_void_p()
        self._font_sub = ctypes.c_void_p()
        self._str_fmt_left = ctypes.c_void_p()
        self._str_fmt_wrap = ctypes.c_void_p()
        self._cached_scale = 0.0

    def _init_gdiplus(self) -> bool:
        if self._gp is not None:
            return True
        try:
            gp = ctypes.windll.gdiplus
            gp.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(_GdiplusStartupInput), ctypes.c_void_p]
            gp.GdiplusStartup.restype = ctypes.c_int
            gp.GdiplusShutdown.argtypes = [ctypes.c_size_t]
            inp = _GdiplusStartupInput(1, None, False, False)
            if gp.GdiplusStartup(ctypes.byref(self._gp_token), ctypes.byref(inp), None) != 0:
                return False

            # Typed signatures for safety on 64-bit Windows
            gp.GdipCreateFromHDC.argtypes = [wt.HDC, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
            gp.GdipSetSmoothingMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            gp.GdipSetTextRenderingHint.argtypes = [ctypes.c_void_p, ctypes.c_int]
            gp.GdipGraphicsClear.argtypes = [ctypes.c_void_p, wt.DWORD]
            gp.GdipCreatePath.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeletePath.argtypes = [ctypes.c_void_p]
            gp.GdipAddPathArc.argtypes = [ctypes.c_void_p] + [ctypes.c_float] * 6
            gp.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
            gp.GdipCreateSolidFill.argtypes = [wt.DWORD, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeleteBrush.argtypes = [ctypes.c_void_p]
            gp.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            gp.GdipFillEllipse.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_float] * 4
            gp.GdipCreatePen1.argtypes = [wt.DWORD, ctypes.c_float, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeletePen.argtypes = [ctypes.c_void_p]
            gp.GdipDrawPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            gp.GdipCreateFontFamilyFromName.argtypes = [wt.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeleteFontFamily.argtypes = [ctypes.c_void_p]
            gp.GdipCreateFont.argtypes = [ctypes.c_void_p, ctypes.c_float, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeleteFont.argtypes = [ctypes.c_void_p]
            gp.GdipCreateStringFormat.argtypes = [ctypes.c_int, wt.LANGID, ctypes.POINTER(ctypes.c_void_p)]
            gp.GdipDeleteStringFormat.argtypes = [ctypes.c_void_p]
            gp.GdipSetStringFormatAlign.argtypes = [ctypes.c_void_p, ctypes.c_int]
            gp.GdipSetStringFormatLineAlign.argtypes = [ctypes.c_void_p, ctypes.c_int]
            gp.GdipSetStringFormatTrimming.argtypes = [ctypes.c_void_p, ctypes.c_int]
            gp.GdipDrawString.argtypes = [
                ctypes.c_void_p, wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p,
                ctypes.POINTER(_RECTF), ctypes.c_void_p, ctypes.c_void_p,
            ]

            self._gp = gp
            # Prefer Segoe UI Variable Text or Segoe UI Semibold; fall back to Segoe UI
            for name in ("Segoe UI Semibold", "Segoe UI", "Arial"):
                fam = ctypes.c_void_p()
                if gp.GdipCreateFontFamilyFromName(name, None, ctypes.byref(fam)) == 0 and fam.value:
                    self._font_family = fam
                    break

            sf_left = ctypes.c_void_p()
            gp.GdipCreateStringFormat(0, 0, ctypes.byref(sf_left))
            gp.GdipSetStringFormatAlign(sf_left, StringAlignmentNear)
            gp.GdipSetStringFormatLineAlign(sf_left, StringAlignmentCenter)
            gp.GdipSetStringFormatTrimming(sf_left, StringTrimmingEllipsisCharacter)
            self._str_fmt_left = sf_left

            sf_wrap = ctypes.c_void_p()
            gp.GdipCreateStringFormat(0, 0, ctypes.byref(sf_wrap))
            gp.GdipSetStringFormatAlign(sf_wrap, StringAlignmentNear)
            gp.GdipSetStringFormatLineAlign(sf_wrap, StringAlignmentNear)
            gp.GdipSetStringFormatTrimming(sf_wrap, StringTrimmingEllipsisCharacter)
            self._str_fmt_wrap = sf_wrap
            return True
        except Exception:
            return False

    def _ensure_fonts(self, scale: float) -> None:
        if not self._gp or not self._font_family.value:
            return
        if abs(self._cached_scale - scale) < 0.01 and self._font_title.value:
            return
        gp = self._gp
        if self._font_title.value:
            gp.GdipDeleteFont(self._font_title)
        if self._font_sub.value:
            gp.GdipDeleteFont(self._font_sub)
        ft = ctypes.c_void_p()
        fs = ctypes.c_void_p()
        gp.GdipCreateFont(self._font_family, ctypes.c_float(13.0 * scale), FontStyleRegular, UnitPixel, ctypes.byref(ft))
        gp.GdipCreateFont(self._font_family, ctypes.c_float(11.5 * scale), FontStyleRegular, UnitPixel, ctypes.byref(fs))
        self._font_title = ft
        self._font_sub = fs
        self._cached_scale = scale

    def create(self) -> bool:
        if os.name != "nt" or self._ready:
            return self._ready
        if not self._init_gdiplus():
            return False

        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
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

        u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u32.DefWindowProcW.restype = LRESULT
        u32.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p,
        ]
        u32.CreateWindowExW.restype = wt.HWND
        u32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
        u32.KillTimer.argtypes = [wt.HWND, ctypes.c_size_t]
        u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        u32.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT]
        u32.UpdateLayeredWindow.argtypes = [
            wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
            wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
            ctypes.POINTER(_BLENDFUNCTION), wt.DWORD,
        ]
        u32.UpdateLayeredWindow.restype = wt.BOOL
        k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        k32.GetModuleHandleW.restype = wt.HINSTANCE

        def _wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_TIMER:
                if wparam == TIMER_HIDE_ID:
                    self.hide()
                elif wparam == TIMER_ANIM_ID:
                    if self._state in ("recording", "processing"):
                        self._phase += 0.38
                        self._render_layered()
                return 0
            if msg == WM_LBUTTONDOWN:
                if self._state == "error":
                    self.hide()
                return 0
            if msg == WM_DESTROY:
                return 0
            return int(u32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wndproc_ref = WNDPROC(_wndproc)
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = OVERLAY_CLASS_NAME
        u32.RegisterClassExW(ctypes.byref(wc))

        ex_style = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
        hwnd = int(
            u32.CreateWindowExW(
                ex_style, OVERLAY_CLASS_NAME, "", WS_POPUP,
                0, 0, 220, 56,
                None, None, hinst, None,
            )
        )
        if not hwnd:
            return False

        self._hwnd = hwnd
        self._ready = True
        return True

    def _dpi_scale(self) -> float:
        try:
            dpi = int(ctypes.windll.user32.GetDpiForWindow(wt.HWND(self._hwnd)))
            if dpi >= 72:
                return dpi / 96.0
        except Exception:
            pass
        return 1.0

    def _render_layered(self) -> None:
        if not self._hwnd or not self._gp:
            return
        u32 = ctypes.windll.user32
        g32 = ctypes.windll.gdi32
        gp = self._gp

        scale = self._dpi_scale()
        self._ensure_fonts(scale)

        shadow_pad = int(round(10 * scale))
        if self._state == "error" and self._detail:
            pill_w, pill_h, radius = 320.0 * scale, 64.0 * scale, 16.0 * scale
        elif self._state == "success":
            pill_w, pill_h, radius = 190.0 * scale, 40.0 * scale, 20.0 * scale
        elif self._state == "processing":
            pill_w, pill_h, radius = 196.0 * scale, 40.0 * scale, 20.0 * scale
        else:
            pill_w, pill_h, radius = 196.0 * scale, 40.0 * scale, 20.0 * scale

        total_w = int(round(pill_w)) + shadow_pad * 2
        total_h = int(round(pill_h)) + shadow_pad * 2

        g32.CreateCompatibleDC.argtypes = [wt.HDC]
        g32.CreateCompatibleDC.restype = wt.HDC
        g32.DeleteDC.argtypes = [wt.HDC]
        g32.CreateDIBSection.argtypes = [wt.HDC, ctypes.POINTER(_BITMAPINFO), wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
        g32.CreateDIBSection.restype = wt.HBITMAP
        g32.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
        g32.SelectObject.restype = wt.HANDLE
        g32.DeleteObject.argtypes = [wt.HANDLE]
        u32.GetDC.argtypes = [wt.HWND]
        u32.GetDC.restype = wt.HDC
        u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]

        screen_dc = u32.GetDC(None)
        mem_dc = g32.CreateCompatibleDC(screen_dc)
        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = total_w
        bmi.bmiHeader.biHeight = -total_h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        bits = ctypes.c_void_p()
        hbmp = g32.CreateDIBSection(mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        old_bmp = g32.SelectObject(mem_dc, hbmp)

        graphics = ctypes.c_void_p()
        gp.GdipCreateFromHDC(mem_dc, ctypes.byref(graphics))
        gp.GdipSetSmoothingMode(graphics, SmoothingModeAntiAlias)
        gp.GdipSetTextRenderingHint(graphics, TextRenderingHintAntiAliasGridFit)
        gp.GdipGraphicsClear(graphics, 0x00000000)

        px = float(shadow_pad)
        py = float(shadow_pad - int(round(1 * scale)))

        # Soft layered ambient shadow (3 gentle translucent passes)
        for spread, alpha in ((5.0, 22), (3.0, 34), (1.5, 44)):
            sp = ctypes.c_void_p()
            gp.GdipCreatePath(0, ctypes.byref(sp))
            _add_round_rect(gp, sp, px - spread * 0.5, py + spread * 0.7, pill_w + spread, pill_h + spread * 0.6, radius + spread * 0.4)
            sb = ctypes.c_void_p()
            gp.GdipCreateSolidFill(_argb(alpha, 0, 0, 0), ctypes.byref(sb))
            gp.GdipFillPath(graphics, sb, sp)
            gp.GdipDeleteBrush(sb)
            gp.GdipDeletePath(sp)

        # Frosted dark capsule body (clean #16171B @ 94% alpha)
        path = ctypes.c_void_p()
        gp.GdipCreatePath(0, ctypes.byref(path))
        _add_round_rect(gp, path, px, py, pill_w, pill_h, radius)
        bg_brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(_argb(240, 22, 23, 27), ctypes.byref(bg_brush))
        gp.GdipFillPath(graphics, bg_brush, path)
        gp.GdipDeleteBrush(bg_brush)

        # Delicate translucent glass rim (NO harsh red border!)
        rim_pen = ctypes.c_void_p()
        rim_color = _argb(38, 255, 255, 255)
        gp.GdipCreatePen1(rim_color, ctypes.c_float(1.0 * scale), UnitPixel, ctypes.byref(rim_pen))
        gp.GdipDrawPath(graphics, rim_pen, path)
        gp.GdipDeletePen(rim_pen)
        gp.GdipDeletePath(path)

        # Dot color per state
        if self._state == "recording":
            pulse = 0.72 + 0.28 * (0.5 + 0.5 * math.sin(self._phase * 1.4))
            dot_clr = _argb(int(255 * pulse), 240, 92, 92)
        elif self._state == "processing":
            dot_clr = _argb(255, 118, 154, 245)
        elif self._state == "success":
            dot_clr = _argb(255, 76, 195, 138)
        else:
            dot_clr = _argb(255, 230, 170, 68)

        text_brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(_argb(245, 244, 246, 249), ctypes.byref(text_brush))
        muted_brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(_argb(215, 165, 172, 184), ctypes.byref(muted_brush))
        dot_brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(dot_clr, ctypes.byref(dot_brush))

        if self._state == "error" and self._detail:
            dr = 4.0 * scale
            gp.GdipFillEllipse(graphics, dot_brush, ctypes.c_float(px + 15 * scale), ctypes.c_float(py + 15 * scale), ctypes.c_float(dr * 2), ctypes.c_float(dr * 2))
            rc_t = _RECTF(px + 28 * scale, py + 8 * scale, pill_w - 40 * scale, 20 * scale)
            gp.GdipDrawString(graphics, self._title or "Attention", -1, self._font_title, ctypes.byref(rc_t), self._str_fmt_left, text_brush)
            rc_d = _RECTF(px + 15 * scale, py + 29 * scale, pill_w - 28 * scale, pill_h - 34 * scale)
            gp.GdipDrawString(graphics, self._detail.replace("\n", " "), -1, self._font_sub, ctypes.byref(rc_d), self._str_fmt_wrap, muted_brush)
        else:
            cy = py + pill_h / 2.0
            dr = 4.0 * scale
            gp.GdipFillEllipse(graphics, dot_brush, ctypes.c_float(px + 15 * scale), ctypes.c_float(cy - dr), ctypes.c_float(dr * 2), ctypes.c_float(dr * 2))

            label = self._title
            if self._state == "recording":
                secs = self._elapsed_ms // 1000
                label = f"{secs // 60}:{secs % 60:02d}"
                # Crisp timer right beside dot, smooth animated capsule bars filling the right!
                rc_t = _RECTF(px + 29 * scale, py, 56 * scale, pill_h)
                gp.GdipDrawString(graphics, label, -1, self._font_title, ctypes.byref(rc_t), self._str_fmt_left, text_brush)
            else:
                text_w = pill_w - (88 * scale if self._state == "processing" else 42 * scale)
                rc_t = _RECTF(px + 29 * scale, py, text_w, pill_h)
                gp.GdipDrawString(graphics, label, -1, self._font_title, ctypes.byref(rc_t), self._str_fmt_left, text_brush)

            if self._state in ("recording", "processing"):
                n_bars = 9 if self._state == "recording" else 5
                bw = 3.0 * scale
                gap = 4.0 * scale
                total_bw = n_bars * bw + (n_bars - 1) * gap
                start_x = px + pill_w - 16.0 * scale - total_bw
                bar_clr = _argb(230, 240, 242, 246) if self._state == "recording" else _argb(220, 140, 170, 245)
                bar_brush = ctypes.c_void_p()
                gp.GdipCreateSolidFill(bar_clr, ctypes.byref(bar_brush))
                levels = list(self._levels)
                for i in range(n_bars):
                    if self._state == "processing":
                        frac = 0.24 + 0.56 * (0.5 + 0.5 * math.sin(self._phase * 1.5 - i * 0.7))
                    else:
                        idx = max(0, len(levels) - n_bars + i)
                        # Gentle living idle ripple so bars always look responsive even on quiet mics
                        idle_wave = 0.16 + 0.10 * (0.5 + 0.5 * math.sin(self._phase * 1.1 + i * 0.8))
                        frac = max(idle_wave, min(1.0, levels[idx]))
                    bh = max(4.0 * scale, 18.0 * scale * frac)
                    bx = start_x + i * (bw + gap)
                    by = cy - bh / 2.0
                    bp = ctypes.c_void_p()
                    gp.GdipCreatePath(0, ctypes.byref(bp))
                    _add_round_rect(gp, bp, bx, by, bw, bh, bw / 2.0)
                    gp.GdipFillPath(graphics, bar_brush, bp)
                    gp.GdipDeletePath(bp)
                gp.GdipDeleteBrush(bar_brush)

        gp.GdipDeleteBrush(dot_brush)
        gp.GdipDeleteBrush(muted_brush)
        gp.GdipDeleteBrush(text_brush)
        gp.GdipDeleteGraphics(graphics)

        # Position cleanly centered horizontally near the lower-middle of the laptop screen
        wa = wt.RECT()
        u32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(wa), 0)
        x = wa.left + ((wa.right - wa.left) - total_w) // 2
        y = wa.bottom - total_h - int(round(44 * scale))

        dst_pt = wt.POINT(x, y)
        src_pt = wt.POINT(0, 0)
        sz = wt.SIZE(total_w, total_h)
        blend = _BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        u32.UpdateLayeredWindow(
            wt.HWND(self._hwnd), screen_dc, ctypes.byref(dst_pt), ctypes.byref(sz),
            mem_dc, ctypes.byref(src_pt), 0, ctypes.byref(blend), ULW_ALPHA,
        )

        g32.SelectObject(mem_dc, old_bmp)
        g32.DeleteObject(hbmp)
        g32.DeleteDC(mem_dc)
        u32.ReleaseDC(None, screen_dc)

    def show_state(self, state: str, title: str = "", detail: str = "", auto_hide_ms: int = 0) -> None:
        if not self._ready and not self.create():
            return
        u32 = ctypes.windll.user32
        u32.KillTimer(wt.HWND(self._hwnd), TIMER_HIDE_ID)
        u32.KillTimer(wt.HWND(self._hwnd), TIMER_ANIM_ID)

        self._state = state
        self._title = title or state.capitalize()
        self._detail = detail
        if state == "recording":
            self._elapsed_ms = 0
            self._phase = 0.0
            self._levels = deque([0.18] * 12, maxlen=12)
            u32.SetTimer(wt.HWND(self._hwnd), TIMER_ANIM_ID, 60, None)
        elif state == "processing":
            self._phase = 0.0
            u32.SetTimer(wt.HWND(self._hwnd), TIMER_ANIM_ID, 55, None)

        self._render_layered()
        u32.ShowWindow(wt.HWND(self._hwnd), SW_SHOWNOACTIVATE)
        self._visible = True

        if auto_hide_ms > 0:
            u32.SetTimer(wt.HWND(self._hwnd), TIMER_HIDE_ID, int(auto_hide_ms), None)

    def update_level(self, level_0_100: int, elapsed_ms: int) -> None:
        if not self._ready or self._state != "recording":
            return
        self._levels.append(max(0.12, min(1.0, level_0_100 / 100.0)))
        self._elapsed_ms = max(0, int(elapsed_ms))
        self._render_layered()

    def hide(self) -> None:
        if not self._hwnd:
            return
        u32 = ctypes.windll.user32
        u32.KillTimer(wt.HWND(self._hwnd), TIMER_HIDE_ID)
        u32.KillTimer(wt.HWND(self._hwnd), TIMER_ANIM_ID)
        u32.ShowWindow(wt.HWND(self._hwnd), SW_HIDE)
        self._visible = False
        self._state = "idle"

    def destroy(self) -> None:
        self.hide()
        if self._hwnd:
            ctypes.windll.user32.DestroyWindow(wt.HWND(self._hwnd))
            self._hwnd = 0
        if self._gp:
            gp = self._gp
            for obj, fn in (
                (self._font_title, gp.GdipDeleteFont),
                (self._font_sub, gp.GdipDeleteFont),
                (self._font_family, gp.GdipDeleteFontFamily),
                (self._str_fmt_left, gp.GdipDeleteStringFormat),
                (self._str_fmt_wrap, gp.GdipDeleteStringFormat),
            ):
                if obj.value:
                    fn(obj)
            if self._gp_token.value:
                gp.GdiplusShutdown(self._gp_token)
                self._gp_token = ctypes.c_size_t(0)
            self._gp = None
        self._ready = False
