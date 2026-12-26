"""Main PySide6 window: calm, centered, fast-switching sidebar navigation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import APP_TITLE, APP_VERSION
from voxflow.ui.correction_page import CorrectionPage
from voxflow.ui.dashboard import DashboardPage
from voxflow.ui.dictionary_page import DictionaryPage
from voxflow.ui.general_settings_page import GeneralSettingsPage
from voxflow.ui.history_page import HistoryPage
from voxflow.ui.icons import create_app_icon
from voxflow.ui.model_manager_page import ModelManagerPage
from voxflow.ui.performance_page import PerformancePage
from voxflow.ui.shortcuts_page import ShortcutsPage
from voxflow.ui.theme import PALETTE
from voxflow.ui.voice_settings import VoiceSettingsPage

_NAV_ITEMS = [
    ("Dashboard", 0),
    ("Voice", 1),
    ("Shortcuts", 2),
    ("Correction", 3),
    ("Dictionary", 4),
    ("Models", 5),
    ("History", 6),
    ("Performance", 7),
    ("Settings", 8),
]


class VoxFlowWindow(QMainWindow):
    """Centered desktop window with quiet navigation and instant tab switching."""

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._force_quit = False
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(create_app_icon("idle", size=64))
        self.resize(960, 640)
        self.setMinimumSize(820, 540)
        self._center_on_screen()

        self._build_ui()
        self._wire_signals()

    def _center_on_screen(self) -> None:
        """Position the window squarely in the middle of the laptop screen."""
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.left() + (geo.width() - self.width()) // 2
        y = geo.top() + (geo.height() - self.height()) // 2
        self.move(max(geo.left(), x), max(geo.top(), y))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._center_on_screen()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        hlay = QHBoxLayout(root)
        hlay.setContentsMargins(0, 0, 0, 0)
        hlay.setSpacing(0)

        # Clean narrow sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(196)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(12, 18, 12, 16)
        s_lay.setSpacing(2)

        # Minimal brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 6, 0)
        brand_row.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(create_app_icon("idle", size=28).pixmap(28, 28))
        b_col = QVBoxLayout()
        b_col.setSpacing(0)
        b_title = QLabel("VoxFlow")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel(f"v{APP_VERSION}")
        b_sub.setObjectName("BrandSubtitle")
        b_col.addWidget(b_title)
        b_col.addWidget(b_sub)
        brand_row.addWidget(logo)
        brand_row.addLayout(b_col, 1)
        s_lay.addLayout(brand_row)
        s_lay.addSpacing(20)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []
        for label, idx in _NAV_ITEMS:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._nav_group.addButton(btn, idx)
            s_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        s_lay.addStretch(1)

        # Quiet offline status footer
        priv = QLabel("●  Offline & private")
        priv.setStyleSheet(
            f"color: {PALETTE['text_muted']}; font-size: 11px; padding: 6px 8px;"
        )
        s_lay.addWidget(priv)

        hlay.addWidget(sidebar)

        # Main Page Stack
        self._stack = QStackedWidget()
        self.dashboard = DashboardPage(self._ctrl)
        self.voice_page = VoiceSettingsPage(self._ctrl)
        self.shortcuts_page = ShortcutsPage(self._ctrl)
        self.correction_page = CorrectionPage(self._ctrl)
        self.dictionary_page = DictionaryPage(self._ctrl)
        self.model_page = ModelManagerPage(self._ctrl)
        self.history_page = HistoryPage(self._ctrl)
        self.perf_page = PerformancePage(self._ctrl)
        self.general_page = GeneralSettingsPage(self._ctrl)

        for page in (
            self.dashboard,
            self.voice_page,
            self.shortcuts_page,
            self.correction_page,
            self.dictionary_page,
            self.model_page,
            self.history_page,
            self.perf_page,
            self.general_page,
        ):
            self._stack.addWidget(page)

        hlay.addWidget(self._stack, 1)
        self.navigate(0)

    def _wire_signals(self) -> None:
        self._nav_group.idClicked.connect(self.navigate)

        self.dashboard.toggle_record_requested.connect(self._ctrl.toggle_dictation)
        self.dashboard.navigate_requested.connect(self.navigate)
        self.dashboard.copy_text_requested.connect(self._ctrl.copy_to_clipboard)
        self.dashboard.quick_setting_changed.connect(self._save_setting)

        self.voice_page.setting_changed.connect(self._save_setting)
        self.correction_page.setting_changed.connect(self._save_setting)
        self.perf_page.setting_changed.connect(self._save_setting)
        self.general_page.setting_changed.connect(self._save_setting)
        self.general_page.reset_all_requested.connect(self._reset_all_settings)

        self.model_page.model_changed.connect(self.dashboard.refresh_all)
        self.history_page.copy_text_requested.connect(self._ctrl.copy_to_clipboard)
        self.history_page.history_changed.connect(self.dashboard.refresh_all)

        self._ctrl.state_changed.connect(self.dashboard.set_dictation_state)
        self._ctrl.history_updated.connect(self._on_history_updated)
        self._ctrl.shortcuts_updated.connect(self.dashboard.refresh_all)
        self._ctrl.metrics_timer.timeout.connect(self._on_metrics_tick)

    def _save_setting(self, key: str, value) -> None:
        self._ctrl.settings.set(key, value)
        if key in ("selected_model", "microphone_device", "recording_mode", "correction_mode", "performance_mode"):
            self.dashboard.refresh_all()
        if key == "performance_mode":
            self.perf_page.refresh_profile_summary()
            self.perf_page.refresh_metrics()

    def _on_history_updated(self) -> None:
        if self.isVisible():
            self.dashboard.refresh_all()
            if self._stack.currentIndex() == 6:
                self.history_page.refresh()

    def _on_metrics_tick(self) -> None:
        if not self.isVisible():
            return
        idx = self._stack.currentIndex()
        if idx == 0:
            self.dashboard.refresh_metrics()
        elif idx == 7:
            self.perf_page.refresh_metrics()

    def _reset_all_settings(self) -> None:
        self._ctrl.settings.reset_defaults()
        self._ctrl.shortcuts.reset_defaults()
        self.voice_page.load_from_settings()
        self.shortcuts_page.refresh()
        self.correction_page.load_from_settings()
        self.perf_page.load_from_settings()
        self.general_page.load_from_settings()
        self.dashboard.refresh_all()

    def navigate(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        if 0 <= index < len(self._nav_buttons):
            self._nav_buttons[index].setChecked(True)
        # Lightweight targeted refresh only (never blocks UI clicks!)
        if index == 0:
            self.dashboard.refresh_all()
        elif index == 2:
            self.shortcuts_page.refresh()
        elif index == 4:
            self.dictionary_page.refresh()
        elif index == 5:
            self.model_page.refresh()
        elif index == 6:
            self.history_page.refresh()
        elif index == 7:
            self.perf_page.refresh_profile_summary()
            self.perf_page.refresh_metrics()
            self.perf_page.refresh_logs()
        elif index == 8:
            self.general_page.load_from_settings()

    def prepare_quit(self) -> None:
        self._force_quit = True

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._force_quit and bool(self._ctrl.settings.get("minimize_to_tray", True)):
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
