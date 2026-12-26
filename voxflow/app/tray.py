"""Windows system tray integration for VoxFlow."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from voxflow.core.constants import APP_TITLE
from voxflow.ui.icons import create_app_icon


class VoxFlowTray(QSystemTrayIcon):
    """System tray icon with live status indication and quick dictation actions."""

    open_requested = Signal()
    start_recording_requested = Signal()
    stop_recording_requested = Signal()
    reprocess_requested = Signal()
    settings_requested = Signal()
    exit_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(create_app_icon("idle", size=64), parent)
        self._recording = False
        self._icons = {
            "idle": create_app_icon("idle", size=64),
            "recording": create_app_icon("recording", size=64),
            "processing": create_app_icon("processing", size=64),
            "error": create_app_icon("error", size=64),
        }
        self.setToolTip(f"{APP_TITLE} — Ready")

        menu = QMenu()
        menu.setStyleSheet(
            "QMenu { background: #141C26; color: #EEF3F8; border: 1px solid #223042; padding: 4px; }"
            "QMenu::item { padding: 6px 20px; border-radius: 5px; }"
            "QMenu::item:selected { background: #0E3A47; color: #22D3EE; }"
            "QMenu::separator { height: 1px; background: #223042; margin: 4px 8px; }"
        )

        act_open = menu.addAction("Open VoxFlow")
        act_open.triggered.connect(self.open_requested.emit)
        menu.addSeparator()

        self._act_start = menu.addAction("Start Recording")
        self._act_start.triggered.connect(self.start_recording_requested.emit)
        self._act_stop = menu.addAction("Stop Recording")
        self._act_stop.triggered.connect(self.stop_recording_requested.emit)
        self._act_stop.setEnabled(False)

        act_reproc = menu.addAction("Reprocess Last Transcription")
        act_reproc.triggered.connect(self.reprocess_requested.emit)
        menu.addSeparator()

        act_settings = menu.addAction("Settings")
        act_settings.triggered.connect(self.settings_requested.emit)
        menu.addSeparator()

        act_exit = menu.addAction("Exit VoxFlow")
        act_exit.triggered.connect(self.exit_requested.emit)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.open_requested.emit()

    def set_state(self, state: str, tooltip_detail: str = "") -> None:
        icon = self._icons.get(state, self._icons["idle"])
        self.setIcon(icon)
        is_rec = state == "recording"
        self._recording = is_rec
        self._act_start.setEnabled(not is_rec and state != "processing")
        self._act_stop.setEnabled(is_rec)
        label = tooltip_detail or state.capitalize()
        self.setToolTip(f"{APP_TITLE} — {label}")

