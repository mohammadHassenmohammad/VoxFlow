"""Clean minimal monochrome app icons for VoxFlow window, tray, and installer."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from voxflow.ui.theme import PALETTE


def create_app_icon(state: str = "idle", size: int = 64) -> QIcon:
    """Render a crisp, understated rounded-square VoxFlow waveform icon."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    bg_rect = QRectF(2, 2, size - 4, size - 4)
    if state == "recording":
        bg = QColor("#2A1616")
        border = QColor(PALETTE["recording"])
        fg = QColor("#F5F6F8")
    elif state == "processing":
        bg = QColor("#192030")
        border = QColor(PALETTE["processing"])
        fg = QColor("#F5F6F8")
    elif state == "error":
        bg = QColor("#2B2214")
        border = QColor(PALETTE["warning"])
        fg = QColor("#F5F6F8")
    else:
        bg = QColor("#181A1F")
        border = QColor("#363B44")
        fg = QColor("#F2F4F7")

    p.setBrush(bg)
    p.setPen(QPen(border, max(1.5, size * 0.04)))
    p.drawRoundedRect(bg_rect, size * 0.24, size * 0.24)

    bar_heights = [0.24, 0.48, 0.62, 0.40, 0.22]
    pen = QPen(fg, max(2.2, size * 0.085), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    cx = size / 2.0
    cy = size / 2.0
    spacing = size * 0.135
    for i, h_frac in enumerate(bar_heights):
        x = cx + (i - 2) * spacing
        half_h = (size * h_frac) / 2.0
        p.drawLine(QPointF(x, cy - half_h), QPointF(x, cy + half_h))

    if state == "recording":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(PALETTE["recording"]))
        r = size * 0.11
        p.drawEllipse(QPointF(size * 0.79, size * 0.21), r, r)

    p.end()
    return QIcon(pix)


def ensure_ico_file(output_path: Path) -> Path:
    """Generate a crisp .ico file for PyInstaller, tray, and Windows installer."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    icon = create_app_icon("idle", size=256)
    pix = icon.pixmap(256, 256)
    pix.save(str(output_path), "ICO")
    return output_path
