"""Dashboard page displaying real live system, model, shortcut, and dictation metrics."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import (
    ACTION_START,
    ACTION_TOGGLE,
    CORRECTION_MODES,
    MODEL_CATALOG,
    PERFORMANCE_MODES,
    RECORDING_MODE_HOLD,
)
from voxflow.core.hardware_detection import detect_hardware, get_process_metrics
from voxflow.core.paths import format_bytes
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import (
    make_card,
    make_key_badge,
    make_page_header,
    make_scroll_page,
    make_stat_card,
)


class DashboardPage(QWidget):
    """Live overview with real stats and quick controls (zero fabricated numbers)."""

    toggle_record_requested = Signal()
    navigate_requested = Signal(int)
    copy_text_requested = Signal(str)
    quick_setting_changed = Signal(str, object)

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Dashboard",
                "Local-first AI voice typing. Press your shortcut in any Windows app to dictate.",
            )
        )

        # Model-missing callout banner (hidden when active model is installed)
        self._missing_banner, miss_lay = make_card(highlight=False, padding=14)
        self._missing_banner.setStyleSheet(
            f"QFrame#Card {{ background: {PALETTE['warning_dim']}; border: 1px solid {PALETTE['warning']}; border-radius: 12px; }}"
        )
        miss_row = QHBoxLayout()
        self._missing_lbl = QLabel(
            "No speech model installed yet. Download the compact Base model (~145 MB) to enable offline transcription."
        )
        self._missing_lbl.setWordWrap(True)
        self._missing_lbl.setStyleSheet("color: #FDE68A; font-weight: 500;")
        miss_btn = QPushButton("Open Model Manager")
        miss_btn.setObjectName("PrimaryButton")
        miss_btn.clicked.connect(lambda: self.navigate_requested.emit(5))
        miss_row.addWidget(self._missing_lbl, 1)
        miss_row.addWidget(miss_btn, 0)
        miss_lay.addLayout(miss_row)
        lay.addWidget(self._missing_banner)

        # Hero status & dictation trigger card
        hero_card, hero_lay = make_card(highlight=True, padding=18)
        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        left_info = QVBoxLayout()
        left_info.setSpacing(5)
        self._status_pill = QLabel("●  Ready")
        self._status_pill.setStyleSheet(
            f"color: {PALETTE['success']}; font-weight: 600; font-size: 12px;"
        )
        self._hero_title = QLabel("Press shortcut to dictate")
        self._hero_title.setStyleSheet("font-size: 17px; font-weight: 600;")
        self._hero_detail = QLabel("")
        self._hero_detail.setObjectName("MutedText")
        self._hero_detail.setWordWrap(True)
        left_info.addWidget(self._status_pill)
        left_info.addWidget(self._hero_title)
        left_info.addWidget(self._hero_detail)
        top_row.addLayout(left_info, 1)

        right_controls = QVBoxLayout()
        right_controls.setSpacing(8)
        right_controls.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._record_btn = QPushButton("Start Dictation")
        self._record_btn.setObjectName("RecordButton")
        self._record_btn.setMinimumWidth(160)
        self._record_btn.clicked.connect(self.toggle_record_requested.emit)
        self._shortcut_badge = make_key_badge("Ctrl+Alt+Space")
        right_controls.addWidget(self._record_btn)
        right_controls.addWidget(self._shortcut_badge)
        top_row.addLayout(right_controls, 0)
        hero_lay.addLayout(top_row)

        # Quick selectors bar
        quick_row = QHBoxLayout()
        quick_row.setSpacing(12)
        quick_row.addWidget(QLabel("Correction:"))
        self._corr_combo = QComboBox()
        for key, label, _ in CORRECTION_MODES:
            self._corr_combo.addItem(label, key)
        self._corr_combo.currentIndexChanged.connect(
            lambda: self.quick_setting_changed.emit("correction_mode", self._corr_combo.currentData())
        )
        quick_row.addWidget(self._corr_combo)

        quick_row.addSpacing(8)
        quick_row.addWidget(QLabel("Performance:"))
        self._perf_combo = QComboBox()
        for key, label, _ in PERFORMANCE_MODES:
            self._perf_combo.addItem(label, key)
        self._perf_combo.currentIndexChanged.connect(
            lambda: self.quick_setting_changed.emit("performance_mode", self._perf_combo.currentData())
        )
        quick_row.addWidget(self._perf_combo)
        quick_row.addStretch(1)
        hero_lay.addLayout(quick_row)

        lay.addWidget(hero_card)

        # Real statistics grid
        grid = QGridLayout()
        grid.setSpacing(12)
        c1, self._val_words, self._sub_words = make_stat_card("Total Words", "0", "0 today")
        c2, self._val_model, self._sub_model = make_stat_card("Speech Model", "Base", "Checking…")
        c3, self._val_mem, self._sub_mem = make_stat_card("CPU / RAM", "—", "VoxFlow process")
        c4, self._val_gpu, self._sub_gpu = make_stat_card("Hardware / Power", "—", "")
        grid.addWidget(c1, 0, 0)
        grid.addWidget(c2, 0, 1)
        grid.addWidget(c3, 1, 0)
        grid.addWidget(c4, 1, 1)
        lay.addLayout(grid)

        # Recent transcription history
        hist_card, hist_lay = make_card(padding=16)
        hdr = QHBoxLayout()
        t = QLabel("Recent Transcriptions")
        t.setObjectName("SectionTitle")
        view_all = QPushButton("View All History")
        view_all.clicked.connect(lambda: self.navigate_requested.emit(6))
        hdr.addWidget(t)
        hdr.addStretch(1)
        hdr.addWidget(view_all)
        hist_lay.addLayout(hdr)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Time", "Transcription", "Mode / Words", "Action"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setMinimumHeight(210)
        hist_lay.addWidget(self._table)
        lay.addWidget(hist_card)

        lay.addStretch(1)
        self.refresh_all()

    def set_dictation_state(self, state: str, detail: str = "") -> None:
        if state == "recording":
            self._status_pill.setText("●  RECORDING — MICROPHONE ACTIVE")
            self._status_pill.setStyleSheet(f"color: {PALETTE['recording']}; font-weight: 700; font-size: 12px;")
            self._hero_title.setText("Listening to your voice…")
            self._record_btn.setText("Stop Recording")
            self._record_btn.setProperty("recording", True)
        elif state == "processing":
            self._status_pill.setText("●  PROCESSING OFFLINE")
            self._status_pill.setStyleSheet(f"color: {PALETTE['processing']}; font-weight: 700; font-size: 12px;")
            self._hero_title.setText(detail or "Transcribing speech…")
            self._record_btn.setText("Processing…")
            self._record_btn.setProperty("recording", False)
        elif state == "error":
            self._status_pill.setText("●  ATTENTION")
            self._status_pill.setStyleSheet(f"color: {PALETTE['warning']}; font-weight: 700; font-size: 12px;")
            self._hero_title.setText(detail or "Action required")
            self._record_btn.setText("Start Dictation")
            self._record_btn.setProperty("recording", False)
        else:
            self._status_pill.setText("●  Ready")
            self._status_pill.setStyleSheet(f"color: {PALETTE['success']}; font-weight: 600; font-size: 12px;")
            self._hero_title.setText("Press shortcut to dictate")
            self._record_btn.setText("Start Dictation")
            self._record_btn.setProperty("recording", False)
        self._record_btn.style().unpolish(self._record_btn)
        self._record_btn.style().polish(self._record_btn)

    def refresh_metrics(self) -> None:
        metrics = get_process_metrics()
        hw = detect_hardware(force_refresh=False)
        self._val_mem.setText(f"{metrics['system_cpu_pct']:.0f}% CPU • {metrics['system_ram_pct']:.0f}% RAM")
        loaded_flag = "model loaded" if self._ctrl.whisper.is_loaded else "model lazy-unloaded"
        self._sub_mem.setText(f"VoxFlow: {metrics['process_ram_mb']:.0f} MB RAM ({loaded_flag})")

        if hw.gpu_name:
            cuda_tag = "CUDA ready" if hw.cuda_available else "CPU mode"
            self._val_gpu.setText(hw.gpu_name.replace("NVIDIA GeForce ", ""))
            batt = f" • {hw.battery_percent}% ({'Battery' if hw.on_battery else 'AC'})" if hw.battery_percent is not None else ""
            self._sub_gpu.setText(f"{hw.gpu_vram_mb} MB VRAM • {cuda_tag}{batt}")
        else:
            self._val_gpu.setText(f"{hw.cpu_cores_physical}C / {hw.cpu_cores_logical}T CPU")
            batt = f" • {hw.battery_percent}% ({'Battery' if hw.on_battery else 'AC'})" if hw.battery_percent is not None else ""
            self._sub_gpu.setText(f"{hw.ram_total_mb // 1024} GB RAM{batt}")

    def refresh_all(self) -> None:
        settings = self._ctrl.settings
        model_key = str(settings.get("selected_model", "base"))
        spec = MODEL_CATALOG.get(model_key)
        installed = self._ctrl.models.is_installed(model_key)
        self._missing_banner.setVisible(not installed)
        if not installed:
            name = spec.display_name if spec else model_key
            self._missing_lbl.setText(
                f"Selected model '{name}' is not installed locally yet. Open Model Manager to download it."
            )

        # Model stat
        model_name = spec.display_name if spec else model_key
        self._val_model.setText(model_name)
        if installed:
            size_b = self._ctrl.models.get_installed_size_bytes(model_key)
            total_b = self._ctrl.models.get_total_storage_bytes()
            self._sub_model.setText(f"Installed ({format_bytes(size_b)}) • All models: {format_bytes(total_b)}")
        else:
            self._sub_model.setText("Not downloaded yet")

        # Shortcut & mic details
        rec_mode = str(settings.get("recording_mode", RECORDING_MODE_HOLD))
        sc_action = ACTION_START if rec_mode == RECORDING_MODE_HOLD else ACTION_TOGGLE
        sc = self._ctrl.shortcuts.get(sc_action) or self._ctrl.shortcuts.get(ACTION_START) or "Unset"
        self._shortcut_badge.setText(sc)
        mic_name = str(settings.get("microphone_device", "")) or "System Default Microphone"
        mode_desc = "Hold to talk" if rec_mode == RECORDING_MODE_HOLD else "Toggle to talk"
        self._hero_detail.setText(f"Mic: {mic_name}  •  Mode: {mode_desc}  •  100% offline transcription")

        # Sync quick dropdowns without emitting signals
        self._corr_combo.blockSignals(True)
        idx = self._corr_combo.findData(settings.get("correction_mode", "smart"))
        if idx >= 0:
            self._corr_combo.setCurrentIndex(idx)
        self._corr_combo.blockSignals(False)

        self._perf_combo.blockSignals(True)
        idx = self._perf_combo.findData(settings.get("performance_mode", "balanced"))
        if idx >= 0:
            self._perf_combo.setCurrentIndex(idx)
        self._perf_combo.blockSignals(False)

        # Real SQLite stats
        stats = self._ctrl.history.get_stats()
        self._val_words.setText(f"{stats['total_words']:,}")
        self._sub_words.setText(f"{stats['today_words']:,} today • {stats['total_entries']:,} dictations")

        # Recent rows
        entries = self._ctrl.history.list_entries(limit=8)
        self._table.setRowCount(len(entries))
        for r, entry in enumerate(entries):
            time_str = entry.created_at.split(" ")[-1][:5] if " " in entry.created_at else entry.created_at
            self._table.setItem(r, 0, QTableWidgetItem(time_str))
            snippet = entry.corrected_text.replace("\n", " ")
            if len(snippet) > 95:
                snippet = snippet[:92] + "…"
            self._table.setItem(r, 1, QTableWidgetItem(snippet))
            self._table.setItem(r, 2, QTableWidgetItem(f"{entry.correction_mode.title()} • {entry.word_count}w"))
            copy_btn = QPushButton("Copy")
            copy_btn.setFixedHeight(26)
            txt = entry.corrected_text
            copy_btn.clicked.connect(lambda _=False, t=txt: self.copy_text_requested.emit(t))
            self._table.setCellWidget(r, 3, copy_btn)

        self.refresh_metrics()

