"""Reusable styled widgets for VoxFlow pages."""

from __future__ import annotations

from collections import deque
from typing import Deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from voxflow.ui.theme import PALETTE


def make_card(highlight: bool = False, padding: int = 16) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("CardHighlight" if highlight else "Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(padding, padding, padding, padding)
    layout.setSpacing(10)
    return (frame, layout)


def make_page_header(title: str, subtitle: str) -> QWidget:
    wrap = QWidget()
    lay = QVBoxLayout(wrap)
    lay.setContentsMargins(0, 0, 0, 4)
    lay.setSpacing(3)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    s.setWordWrap(True)
    lay.addWidget(t)
    lay.addWidget(s)
    return wrap


def make_scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(24, 20, 24, 24)
    layout.setSpacing(16)
    scroll.setWidget(content)
    return (scroll, layout)


def make_stat_card(label: str, value: str = "—", sub: str = "") -> tuple[QFrame, QLabel, QLabel]:
    card, lay = make_card(padding=14)
    lay.setSpacing(4)
    lbl = QLabel(label)
    lbl.setObjectName("StatLabel")
    val = QLabel(value)
    val.setObjectName("StatValue")
    val.setWordWrap(True)
    sub_lbl = QLabel(sub)
    sub_lbl.setObjectName("MutedText")
    sub_lbl.setWordWrap(True)
    lay.addWidget(lbl)
    lay.addWidget(val)
    if sub is not None:
        lay.addWidget(sub_lbl)
    return (card, val, sub_lbl)


def make_key_badge(text: str) -> QLabel:
    badge = QLabel(text or "Unset")
    badge.setObjectName("Badge")
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return badge


def make_row(label: str, widget: QWidget, hint: str = "") -> QWidget:
    row = QWidget()
    outer = QHBoxLayout(row)
    outer.setContentsMargins(0, 2, 0, 2)
    outer.setSpacing(16)
    left = QVBoxLayout()
    left.setSpacing(2)
    lbl = QLabel(label)
    lbl.setStyleSheet("font-weight: 500;")
    left.addWidget(lbl)
    if hint:
        h = QLabel(hint)
        h.setObjectName("MutedText")
        h.setWordWrap(True)
        left.addWidget(h)
    outer.addLayout(left, 1)
    outer.addWidget(widget, 0)
    return row


class WaveformWidget(QWidget):
    """Smooth low-CPU animated audio bar waveform widget."""

    def __init__(self, bar_count: int = 22, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bar_count = bar_count
        self._levels: Deque[float] = deque([0.08] * bar_count, maxlen=bar_count)
        self._mode = "idle"  # idle | recording | processing | success | error
        self._phase = 0.0
        self.setMinimumHeight(28)
        self.setMinimumWidth(88)

    def push_level(self, level: float) -> None:
        clamped = max(0.06, min(1.0, float(level)))
        self._levels.append(clamped)
        self.update()

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode == "idle":
            self._levels = deque([0.08] * self._bar_count, maxlen=self._bar_count)
        self.update()

    def step_pulse(self) -> None:
        self._phase += 0.35
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        n = self._bar_count
        gap = 2.5
        bar_w = max(2.0, (w - gap * (n - 1)) / n)

        if self._mode == "recording":
            color = QColor(PALETTE["recording"])
        elif self._mode == "processing":
            color = QColor(PALETTE["processing"])
        elif self._mode == "success":
            color = QColor(PALETTE["success"])
        elif self._mode == "error":
            color = QColor(PALETTE["warning"])
        else:
            color = QColor(PALETTE["accent"])

        p.setPen(Qt.PenStyle.NoPen)
        import math

        levels = list(self._levels)
        for i in range(n):
            if self._mode == "processing":
                frac = 0.22 + 0.52 * (0.5 + 0.5 * math.sin(self._phase - i * 0.45))
            elif self._mode == "success":
                frac = 0.25 + 0.2 * math.sin(i * 0.5)
            else:
                frac = levels[i] if i < len(levels) else 0.08
            bar_h = max(3.5, h * 0.88 * frac)
            x = i * (bar_w + gap)
            y = (h - bar_h) / 2.0
            alpha = 235 if self._mode in ("recording", "processing") else 185
            c = QColor(color)
            c.setAlpha(alpha)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, y, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)
        p.end()

