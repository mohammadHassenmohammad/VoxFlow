"""General Settings page: startup, tray behavior, overlay preferences, and app info."""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import APP_TITLE, APP_VERSION
from voxflow.core.paths import format_bytes, get_app_data_dir, get_directory_size_bytes
from voxflow.core.startup import is_startup_enabled, set_startup_enabled
from voxflow.ui.widgets import make_card, make_page_header, make_row, make_scroll_page


class GeneralSettingsPage(QWidget):
    """Startup, system tray, floating overlay, and reset controls."""

    setting_changed = Signal(str, object)
    reset_all_requested = Signal()

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._build_ui()
        self.load_from_settings()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "General Settings",
                "Control background operation, Windows startup, floating overlay layout, and application data.",
            )
        )

        # Behavior card
        beh_card, beh_lay = make_card()
        t1 = QLabel("System Tray & Startup")
        t1.setObjectName("SectionTitle")
        beh_lay.addWidget(t1)

        self._startup_chk = QCheckBox("Start VoxFlow automatically when I sign in to Windows")
        self._startup_chk.toggled.connect(self._on_startup_toggled)
        beh_lay.addWidget(self._startup_chk)

        self._min_tray_chk = QCheckBox("Keep Wake-on-Key listener ready in tray after closing (~3.4 MB idle RAM)")
        self._min_tray_chk.toggled.connect(lambda v: self.setting_changed.emit("minimize_to_tray", v))
        beh_lay.addWidget(self._min_tray_chk)

        self._start_min_chk = QCheckBox("Start minimized to system tray")
        self._start_min_chk.toggled.connect(lambda v: self.setting_changed.emit("start_minimized", v))
        beh_lay.addWidget(self._start_min_chk)

        self._notif_chk = QCheckBox("Show tray notifications for important alerts and errors")
        self._notif_chk.toggled.connect(lambda v: self.setting_changed.emit("show_notifications", v))
        beh_lay.addWidget(self._notif_chk)
        lay.addWidget(beh_card)

        # Floating overlay card
        ov_card, ov_lay = make_card()
        t2 = QLabel("Floating Recording Overlay")
        t2.setObjectName("SectionTitle")
        ov_lay.addWidget(t2)

        self._ov_enabled = QCheckBox("Show compact floating overlay while recording and processing")
        self._ov_enabled.toggled.connect(lambda v: self.setting_changed.emit("overlay_enabled", v))
        ov_lay.addWidget(self._ov_enabled)

        self._ov_top = QCheckBox("Keep floating overlay always on top")
        self._ov_top.toggled.connect(lambda v: self.setting_changed.emit("overlay_always_on_top", v))
        ov_lay.addWidget(self._ov_top)

        self._ov_pos = QComboBox()
        for val, label in (
            ("bottom_center", "Bottom Center (Default)"),
            ("bottom_right", "Bottom Right"),
            ("bottom_left", "Bottom Left"),
            ("top_center", "Top Center"),
            ("top_right", "Top Right"),
            ("top_left", "Top Left"),
            ("custom", "Custom (Last Dragged Position)"),
        ):
            self._ov_pos.addItem(label, val)
        self._ov_pos.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("overlay_position", self._ov_pos.currentData())
        )
        ov_lay.addWidget(make_row("Overlay Position", self._ov_pos, "You can also drag the overlay directly when visible."))

        preview_btn = QPushButton("Preview Pill")
        preview_btn.clicked.connect(lambda: self._ctrl.preview_overlay())
        ov_lay.addWidget(make_row("Test Appearance", preview_btn))
        lay.addWidget(ov_card)

        # Data & About card
        about_card, about_lay = make_card()
        t3 = QLabel("About & Storage")
        t3.setObjectName("SectionTitle")
        about_lay.addWidget(t3)

        self._about_lbl = QLabel("")
        self._about_lbl.setWordWrap(True)
        self._about_lbl.setObjectName("MutedText")
        about_lay.addWidget(self._about_lbl)

        btns = QHBoxLayout()
        open_data_btn = QPushButton("Open App Data Folder")
        open_data_btn.clicked.connect(self._open_data_dir)
        reset_btn = QPushButton("Reset All Settings")
        reset_btn.setObjectName("DangerButton")
        reset_btn.clicked.connect(self._confirm_reset)
        btns.addWidget(open_data_btn)
        btns.addStretch(1)
        btns.addWidget(reset_btn)
        about_lay.addLayout(btns)
        lay.addWidget(about_card)

        lay.addStretch(1)

    def _on_startup_toggled(self, checked: bool) -> None:
        ok = set_startup_enabled(checked)
        if not ok and os.name == "nt":
            QMessageBox.warning(self, "Startup Setting", "Could not update Windows startup registry entry.")
        self.setting_changed.emit("start_with_windows", checked if ok else is_startup_enabled())

    def _open_data_dir(self) -> None:
        d = get_app_data_dir()
        if os.name == "nt":
            os.startfile(str(d))  # type: ignore[attr-defined]

    def _confirm_reset(self) -> None:
        reply = QMessageBox.question(
            self,
            "Reset Settings",
            "Reset all VoxFlow settings and shortcuts back to defaults?\n(Your downloaded models and dictionary will NOT be deleted.)",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.reset_all_requested.emit()

    def load_from_settings(self) -> None:
        s = self._ctrl.settings
        self._startup_chk.blockSignals(True)
        self._startup_chk.setChecked(is_startup_enabled())
        self._startup_chk.blockSignals(False)

        for chk, key in (
            (self._min_tray_chk, "minimize_to_tray"),
            (self._start_min_chk, "start_minimized"),
            (self._notif_chk, "show_notifications"),
            (self._ov_enabled, "overlay_enabled"),
            (self._ov_top, "overlay_always_on_top"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(s.get(key, False)))
            chk.blockSignals(False)

        self._ov_pos.blockSignals(True)
        idx = self._ov_pos.findData(s.get("overlay_position", "bottom_center"))
        if idx >= 0:
            self._ov_pos.setCurrentIndex(idx)
        self._ov_pos.blockSignals(False)

        data_dir = get_app_data_dir()
        total_b = get_directory_size_bytes(data_dir)
        models_b = self._ctrl.models.get_total_storage_bytes()
        self._about_lbl.setText(
            f"{APP_TITLE} v{APP_VERSION}\n"
            f"Local-first Windows voice typing powered by Faster-Whisper, CTranslate2, PySide6-Essentials, "
            f"and native Win32 APIs.\n\n"
            f"App Data: {data_dir} ({format_bytes(total_b)})\n"
            f"Models Storage: {format_bytes(models_b)}"
        )

