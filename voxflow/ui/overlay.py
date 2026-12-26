"""Compact, draggable floating recording overlay with waveform, duration, and status."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import WaveformWidget


class FloatingOverlay(QWidget):
    """Minimal, non-intrusive floating pill showing live dictation status."""

    stop_requested = Signal()
    cancel_requested = Signal()
    copy_requested = Signal(str)
    position_changed = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._drag_offset: QPoint | None = None
        self._state = "idle"
        self._last_text = ""
        self._animations_enabled = True
        self._always_on_top = True
        self._position_mode = "bottom_center"
        self._custom_x = -1
        self._custom_y = -1

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(75)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._setup_flags()
        self._build_ui()

    def _setup_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        # Never steal focus from Word/Chrome/VS Code when overlay appears!
        flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)

        self._dot = QLabel("●")
        self._dot.setStyleSheet(f"color: {PALETTE['recording']}; font-size: 12px; font-weight: bold;")
        row.addWidget(self._dot)

        self._waveform = WaveformWidget(bar_count=18)
        self._waveform.setFixedSize(112, 26)
        row.addWidget(self._waveform)

        info_col = QVBoxLayout()
        info_col.setSpacing(0)
        self._status_lbl = QLabel("Ready")
        self._status_lbl.setStyleSheet(f"color: {PALETTE['text_primary']}; font-weight: 600; font-size: 12px;")
        self._timer_lbl = QLabel("00:00")
        self._timer_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 11px;")
        info_col.addWidget(self._status_lbl)
        info_col.addWidget(self._timer_lbl)
        row.addLayout(info_col, 1)

        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setFixedHeight(26)
        self._stop_btn.setStyleSheet(
            f"QPushButton {{ background: {PALETTE['danger_dim']}; border: 1px solid {PALETTE['recording']}; "
            f"color: {PALETTE['recording']}; border-radius: 7px; padding: 2px 10px; font-size: 11px; font-weight: 600; }}"
            "QPushButton:hover { background: #5A1529; }"
        )
        self._stop_btn.clicked.connect(self.stop_requested.emit)
        row.addWidget(self._stop_btn)

        self._cancel_btn = QPushButton("✕")
        self._cancel_btn.setFixedSize(26, 26)
        self._cancel_btn.setToolTip("Dismiss / Cancel (Esc)")
        self._cancel_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid {PALETTE['border']}; "
            f"color: {PALETTE['text_secondary']}; border-radius: 7px; padding: 0; font-size: 12px; }}"
            f"QPushButton:hover {{ color: {PALETTE['text_primary']}; background: {PALETTE['bg_card_hover']}; }}"
        )
        self._cancel_btn.clicked.connect(self._on_close_clicked)
        row.addWidget(self._cancel_btn)

        self._copy_btn = QPushButton("Copy")
        self._copy_btn.setFixedHeight(26)
        self._copy_btn.setStyleSheet(
            f"QPushButton {{ background: {PALETTE['accent_dim']}; border: 1px solid {PALETTE['accent']}; "
            f"color: {PALETTE['accent']}; border-radius: 7px; padding: 2px 10px; font-size: 11px; font-weight: 600; }}"
        )
        self._copy_btn.clicked.connect(lambda: self.copy_requested.emit(self._last_text))
        self._copy_btn.hide()
        row.addWidget(self._copy_btn)

        outer.addLayout(row)

        self._preview_lbl = QLabel("")
        self._preview_lbl.setWordWrap(True)
        self._preview_lbl.setMaximumWidth(360)
        self._preview_lbl.setStyleSheet(
            f"color: {PALETTE['text_secondary']}; font-size: 11px; padding-top: 2px;"
        )
        self._preview_lbl.hide()
        outer.addWidget(self._preview_lbl)

        self.setMinimumWidth(290)

    def configure(
        self,
        always_on_top: bool,
        position_mode: str,
        custom_x: int,
        custom_y: int,
        animations_enabled: bool,
    ) -> None:
        needs_flags = always_on_top != self._always_on_top
        self._always_on_top = always_on_top
        self._position_mode = position_mode
        self._custom_x = custom_x
        self._custom_y = custom_y
        self._animations_enabled = animations_enabled
        if needs_flags:
            was_vis = self.isVisible()
            self._setup_flags()
            if was_vis:
                self.show()
        self._place_overlay()

    def _place_overlay(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        self.adjustSize()
        w = max(self.width(), 300)
        h = max(self.height(), 56)
        margin = 24

        if self._position_mode == "custom" and self._custom_x >= 0 and self._custom_y >= 0:
            x = min(max(geo.left(), self._custom_x), geo.right() - w)
            y = min(max(geo.top(), self._custom_y), geo.bottom() - h)
        elif self._position_mode == "top_left":
            x, y = geo.left() + margin, geo.top() + margin
        elif self._position_mode == "top_center":
            x, y = geo.center().x() - w // 2, geo.top() + margin
        elif self._position_mode == "top_right":
            x, y = geo.right() - w - margin, geo.top() + margin
        elif self._position_mode == "bottom_left":
            x, y = geo.left() + margin, geo.bottom() - h - margin
        elif self._position_mode == "bottom_right":
            x, y = geo.right() - w - margin, geo.bottom() - h - margin
        else:
            # bottom_center default
            x, y = geo.center().x() - w // 2, geo.bottom() - h - margin
        self.move(x, y)

    def _on_close_clicked(self) -> None:
        if self._state in ("recording", "processing"):
            self.cancel_requested.emit()
        else:
            self._hide_timer.stop()
            self.hide()

    def show_recording(self, target_hint: str = "") -> None:
        self._hide_timer.stop()
        self._state = "recording"
        self._last_text = ""
        self._dot.setStyleSheet(f"color: {PALETTE['recording']}; font-size: 14px; font-weight: bold;")
        self._status_lbl.setText("Listening…")
        self._timer_lbl.setText("00:00")
        self._timer_lbl.show()
        self._waveform.set_mode("recording")
        self._waveform.show()
        self._stop_btn.show()
        self._cancel_btn.show()
        self._copy_btn.hide()
        if target_hint:
            self._preview_lbl.setText(f"Target: {target_hint}")
            self._preview_lbl.show()
        else:
            self._preview_lbl.hide()
        self._place_overlay()
        self.show()
        self._anim_timer.stop()

    def update_level(self, level: float, elapsed_s: float) -> None:
        if self._state != "recording":
            return
        mins = int(elapsed_s) // 60
        secs = int(elapsed_s) % 60
        self._timer_lbl.setText(f"{mins:02d}:{secs:02d}")
        if self._animations_enabled:
            self._waveform.push_level(level)

    def show_processing(self, label: str = "Transcribing…") -> None:
        self._hide_timer.stop()
        self._state = "processing"
        self._dot.setStyleSheet(f"color: {PALETTE['processing']}; font-size: 14px; font-weight: bold;")
        self._status_lbl.setText(label)
        self._timer_lbl.show()
        self._waveform.set_mode("processing")
        self._waveform.show()
        self._stop_btn.hide()
        self._cancel_btn.show()
        self._copy_btn.hide()
        if self._animations_enabled:
            self._anim_timer.start()
        self._place_overlay()
        self.show()

    def show_success(self, message: str, preview_text: str = "", show_copy: bool = False, auto_hide_ms: int = 2400) -> None:
        self._anim_timer.stop()
        self._state = "success"
        self._last_text = preview_text
        self._dot.setStyleSheet(f"color: {PALETTE['success']}; font-size: 14px; font-weight: bold;")
        self._status_lbl.setText(message)
        self._timer_lbl.hide()
        self._waveform.set_mode("success")
        self._waveform.show()
        self._stop_btn.hide()
        self._cancel_btn.hide()
        self._copy_btn.setVisible(show_copy and bool(preview_text))
        if preview_text:
            snippet = preview_text.replace("\n", " ")
            if len(snippet) > 95:
                snippet = snippet[:92] + "…"
            self._preview_lbl.setText(snippet)
            self._preview_lbl.show()
        else:
            self._preview_lbl.hide()
        self._place_overlay()
        self.show()
        self._hide_timer.start(auto_hide_ms)

    def show_error(self, message: str, copy_text: str = "", auto_hide_ms: int = 6000) -> None:
        self._anim_timer.stop()
        self._state = "error"
        self._last_text = copy_text
        self._dot.setStyleSheet(f"color: {PALETTE['warning']}; font-size: 14px; font-weight: bold;")
        self._status_lbl.setText("Attention")
        self._timer_lbl.hide()
        self._waveform.hide()
        self._stop_btn.hide()
        self._cancel_btn.show()
        self._copy_btn.setVisible(bool(copy_text))
        clean_msg = message.strip()
        if len(clean_msg) > 260:
            clean_msg = clean_msg[:257] + "…"
        self._preview_lbl.setText(clean_msg)
        self._preview_lbl.show()
        self._place_overlay()
        self.show()
        self._hide_timer.start(auto_hide_ms)

    def _on_anim_tick(self) -> None:
        if self._state == "processing" and self._animations_enabled:
            self._waveform.step_pulse()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        bg = QColor("#16181C")
        bg.setAlpha(246)
        if self._state == "recording":
            border = QColor(PALETTE["recording"])
            border.setAlpha(185)
        elif self._state == "processing":
            border = QColor(PALETTE["border"])
            border.setAlpha(230)
        elif self._state == "success":
            border = QColor(PALETTE["success"])
            border.setAlpha(175)
        elif self._state == "error":
            border = QColor(PALETTE["warning"])
            border.setAlpha(185)
        else:
            border = QColor(PALETTE["border"])
        p.setBrush(bg)
        p.setPen(QPen(border, 1.2))
        p.drawRoundedRect(rect, 22, 22)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            pos = self.pos()
            self._position_mode = "custom"
            self._custom_x = pos.x()
            self._custom_y = pos.y()
            self.position_changed.emit(pos.x(), pos.y())
            event.accept()

