"""Performance & Privacy page: power profiles, real telemetry, unload model, privacy controls."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import PERFORMANCE_MODES
from voxflow.core.hardware_detection import detect_hardware, get_process_metrics
from voxflow.core.logging_config import get_recent_logs
from voxflow.core.performance import resolve_runtime_profile
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import make_card, make_page_header, make_row, make_scroll_page


class PerformancePage(QWidget):
    """Controls Battery Saver / Balanced / Performance profiles and privacy settings."""

    setting_changed = Signal(str, object)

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
                "Performance & Privacy",
                "Optimize battery life, CPU/GPU usage, memory footprint, and local-only privacy controls.",
            )
        )

        # Performance profile card
        perf_card, perf_lay = make_card()
        t1 = QLabel("Power & Inference Profile")
        t1.setObjectName("SectionTitle")
        perf_lay.addWidget(t1)

        self._perf_combo = QComboBox()
        for key, label, desc in PERFORMANCE_MODES:
            self._perf_combo.addItem(f"{label} — {desc}", key)
        self._perf_combo.currentIndexChanged.connect(self._on_perf_mode_changed)
        perf_lay.addWidget(make_row("Active Profile", self._perf_combo))

        self._resolved_lbl = QLabel("")
        self._resolved_lbl.setWordWrap(True)
        self._resolved_lbl.setStyleSheet(
            f"background: {PALETTE['bg_input']}; border: 1px solid {PALETTE['border_subtle']}; "
            f"border-radius: 8px; padding: 10px; color: {PALETTE['accent']}; font-size: 12px;"
        )
        perf_lay.addWidget(self._resolved_lbl)

        self._beam_override = QSpinBox()
        self._beam_override.setRange(0, 8)
        self._beam_override.setSpecialValueText("Auto (profile default)")
        self._beam_override.valueChanged.connect(lambda v: self.setting_changed.emit("beam_size_override", v))
        perf_lay.addWidget(make_row("Beam Size Override", self._beam_override, "Higher beam improves accuracy slightly at higher CPU/GPU cost."))

        self._unload_override = QSpinBox()
        self._unload_override.setRange(-1, 3600)
        self._unload_override.setSingleStep(30)
        self._unload_override.setSpecialValueText("Auto (profile default)")
        self._unload_override.setSuffix(" s")
        self._unload_override.valueChanged.connect(lambda v: self.setting_changed.emit("model_idle_unload_seconds", v))
        perf_lay.addWidget(make_row("Idle Model Unload Timer", self._unload_override, "0 = keep model loaded while VoxFlow runs."))

        mem_row = QHBoxLayout()
        self._metrics_lbl = QLabel("")
        self._metrics_lbl.setObjectName("MutedText")
        unload_btn = QPushButton("Unload Model Now")
        unload_btn.clicked.connect(self._unload_now)
        mem_row.addWidget(self._metrics_lbl, 1)
        mem_row.addWidget(unload_btn)
        perf_lay.addLayout(mem_row)
        lay.addWidget(perf_card)

        # Privacy card
        priv_card, priv_lay = make_card()
        t2 = QLabel("Privacy Guarantees & Controls")
        t2.setObjectName("SectionTitle")
        priv_lay.addWidget(t2)

        guarantees = QLabel(
            "✓ 100% offline speech recognition   •   ✓ No account or API key required   •   "
            "✓ Zero analytics or telemetry   •   ✓ No automatic audio/text uploads   •   "
            "✓ Microphone activates only on explicit dictation"
        )
        guarantees.setWordWrap(True)
        guarantees.setStyleSheet(f"color: {PALETTE['success']}; font-size: 12px; font-weight: 500;")
        priv_lay.addWidget(guarantees)

        self._hist_enabled = QCheckBox("Save transcription history locally in SQLite")
        self._hist_enabled.toggled.connect(lambda v: self.setting_changed.emit("history_enabled", v))
        priv_lay.addWidget(self._hist_enabled)

        self._log_text = QCheckBox("Allow dictated text snippets inside diagnostic logs (not recommended)")
        self._log_text.toggled.connect(lambda v: self.setting_changed.emit("log_dictated_text", v))
        priv_lay.addWidget(self._log_text)

        self._auto_clear_days = QSpinBox()
        self._auto_clear_days.setRange(0, 365)
        self._auto_clear_days.setSpecialValueText("Never")
        self._auto_clear_days.setSuffix(" days")
        self._auto_clear_days.valueChanged.connect(lambda v: self.setting_changed.emit("auto_clear_history_days", v))
        priv_lay.addWidget(make_row("Auto-Clear Old History", self._auto_clear_days, "Automatically prune entries older than this on startup."))
        lay.addWidget(priv_card)

        # Diagnostics log card
        log_card, log_lay = make_card()
        l_hdr = QHBoxLayout()
        t3 = QLabel("Diagnostic Logs (Privacy-Safe)")
        t3.setObjectName("SectionTitle")
        ref_btn = QPushButton("Refresh Logs")
        ref_btn.clicked.connect(self.refresh_logs)
        l_hdr.addWidget(t3)
        l_hdr.addStretch(1)
        l_hdr.addWidget(ref_btn)
        log_lay.addLayout(l_hdr)
        self._logs_view = QPlainTextEdit()
        self._logs_view.setReadOnly(True)
        self._logs_view.setMinimumHeight(140)
        self._logs_view.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        log_lay.addWidget(self._logs_view)
        lay.addWidget(log_card)

        lay.addStretch(1)

    def _on_perf_mode_changed(self) -> None:
        mode = str(self._perf_combo.currentData() or "balanced")
        self.setting_changed.emit("performance_mode", mode)
        self.refresh_profile_summary()

    def _unload_now(self) -> None:
        self._ctrl.whisper.unload()
        self.refresh_metrics()

    def refresh_profile_summary(self) -> None:
        s = self._ctrl.settings
        hw = detect_hardware(force_refresh=False)
        profile = resolve_runtime_profile(
            mode=str(s.get("performance_mode", "balanced")),
            hw=hw,
            beam_size_override=int(s.get("beam_size_override", 0)),
            idle_unload_override=int(s.get("model_idle_unload_seconds", -1)),
        )
        unload_str = "Never" if profile.idle_unload_seconds == 0 else f"{profile.idle_unload_seconds}s"
        self._resolved_lbl.setText(
            f"Active Config: {profile.device.upper()} ({profile.compute_type})  •  "
            f"CPU Threads: {profile.cpu_threads}  •  Beam Size: {profile.beam_size}  •  "
            f"Idle Unload: {unload_str}\n{profile.description}"
        )

    def refresh_metrics(self) -> None:
        m = get_process_metrics()
        hw = detect_hardware(force_refresh=False)
        state = f"Loaded ({self._ctrl.whisper.loaded_info['model_key']})" if self._ctrl.whisper.is_loaded else "Lazy-unloaded"
        batt = ""
        if hw.battery_percent is not None:
            batt = f"  •  Power: {hw.battery_percent}% ({'Battery' if hw.on_battery else 'AC'})"
        self._metrics_lbl.setText(
            f"Process RAM: {m['process_ram_mb']:.1f} MB  •  System CPU: {m['system_cpu_pct']:.0f}%  •  Model: {state}{batt}"
        )

    def refresh_logs(self) -> None:
        self._logs_view.setPlainText("\n".join(get_recent_logs(120)))

    def load_from_settings(self) -> None:
        s = self._ctrl.settings
        self._perf_combo.blockSignals(True)
        idx = self._perf_combo.findData(s.get("performance_mode", "balanced"))
        if idx >= 0:
            self._perf_combo.setCurrentIndex(idx)
        self._perf_combo.blockSignals(False)

        self._beam_override.blockSignals(True)
        self._beam_override.setValue(int(s.get("beam_size_override", 0)))
        self._beam_override.blockSignals(False)

        self._unload_override.blockSignals(True)
        self._unload_override.setValue(int(s.get("model_idle_unload_seconds", -1)))
        self._unload_override.blockSignals(False)

        self._hist_enabled.blockSignals(True)
        self._hist_enabled.setChecked(bool(s.get("history_enabled", True)))
        self._hist_enabled.blockSignals(False)

        self._log_text.blockSignals(True)
        self._log_text.setChecked(bool(s.get("log_dictated_text", False)))
        self._log_text.blockSignals(False)

        self._auto_clear_days.blockSignals(True)
        self._auto_clear_days.setValue(int(s.get("auto_clear_history_days", 0)))
        self._auto_clear_days.blockSignals(False)

        self.refresh_profile_summary()
        self.refresh_metrics()
        self.refresh_logs()

