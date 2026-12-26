"""Voice Settings page: microphone, recording mode, language, Silero VAD, and insertion."""

from __future__ import annotations

import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from voxflow.audio.microphone_manager import list_microphones
from voxflow.audio.vad import download_silero_model, is_silero_installed
from voxflow.core.constants import (
    INSERT_CLIPBOARD,
    INSERT_COPY_ONLY,
    INSERT_SENDINPUT,
    LANGUAGES,
    RECORDING_MODE_HOLD,
    RECORDING_MODE_TOGGLE,
)
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import make_card, make_page_header, make_row, make_scroll_page


class VoiceSettingsPage(QWidget):
    """Configures microphone capture, VAD, language, and Windows text insertion."""

    setting_changed = Signal(str, object)
    _vad_status_sig = Signal(str, bool)

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._vad_status_sig.connect(self._on_vad_status)
        self._build_ui()
        self.load_from_settings()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Voice & Insertion Settings",
                "Select your microphone, speaking language, Voice Activity Detection, and automatic insertion behavior.",
            )
        )

        # Microphone & Recording
        mic_card, mic_lay = make_card()
        t1 = QLabel("Microphone & Capture")
        t1.setObjectName("SectionTitle")
        mic_lay.addWidget(t1)

        mic_picker_row = QHBoxLayout()
        self._mic_combo = QComboBox()
        self._mic_combo.setMinimumWidth(260)
        self._mic_combo.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("microphone_device", self._mic_combo.currentData() or "")
        )
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(lambda: self.refresh_microphones(force_rescan=True))
        mic_picker_row.addWidget(self._mic_combo, 1)
        mic_picker_row.addWidget(refresh_btn, 0)
        mic_wrap = QWidget()
        mic_wrap.setLayout(mic_picker_row)
        mic_lay.addWidget(make_row("Input Microphone", mic_wrap, "Microphone opens strictly during dictation—never in the background."))

        self._rec_mode = QComboBox()
        self._rec_mode.addItem("Hold to Talk (Press & Hold)", RECORDING_MODE_HOLD)
        self._rec_mode.addItem("Toggle to Talk (Press Once / Again)", RECORDING_MODE_TOGGLE)
        self._rec_mode.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("recording_mode", self._rec_mode.currentData())
        )
        mic_lay.addWidget(make_row("Recording Mode", self._rec_mode, "Switch between push-to-talk hold and toggle modes."))

        self._lang_combo = QComboBox()
        for code, label in LANGUAGES:
            self._lang_combo.addItem(label, code)
        self._lang_combo.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("language", self._lang_combo.currentData())
        )
        mic_lay.addWidget(make_row("Recognition Language", self._lang_combo, "Indian English mode tunes punctuation and technical vocabulary."))

        self._post_roll = QSpinBox()
        self._post_roll.setRange(0, 900)
        self._post_roll.setSuffix(" ms")
        self._post_roll.valueChanged.connect(lambda v: self.setting_changed.emit("post_roll_ms", v))
        mic_lay.addWidget(make_row("Ending Tail Buffer", self._post_roll, "Prevents clipping the final word when releasing your shortcut."))

        self._max_dur = QSpinBox()
        self._max_dur.setRange(15, 600)
        self._max_dur.setSuffix(" sec")
        self._max_dur.valueChanged.connect(lambda v: self.setting_changed.emit("max_recording_seconds", v))
        mic_lay.addWidget(make_row("Maximum Recording Length", self._max_dur, "Safety stop limit to prevent accidentally leaving the mic open."))

        self._sound_cues = QCheckBox("Play subtle start / stop audio cue")
        self._sound_cues.toggled.connect(lambda v: self.setting_changed.emit("play_sound_cues", v))
        mic_lay.addWidget(self._sound_cues)
        lay.addWidget(mic_card)

        # VAD card
        vad_card, vad_lay = make_card()
        t2 = QLabel("Voice Activity Detection (Silero VAD)")
        t2.setObjectName("SectionTitle")
        vad_lay.addWidget(t2)

        self._vad_enabled = QCheckBox("Enable Voice Activity Detection (skips dead silence)")
        self._vad_enabled.toggled.connect(lambda v: self.setting_changed.emit("vad_enabled", v))
        vad_lay.addWidget(self._vad_enabled)

        self._auto_silence = QCheckBox("Auto-stop recording after silence pause (useful in Toggle mode)")
        self._auto_silence.toggled.connect(lambda v: self.setting_changed.emit("auto_stop_on_silence", v))
        vad_lay.addWidget(self._auto_silence)

        self._silence_ms = QSpinBox()
        self._silence_ms.setRange(700, 6000)
        self._silence_ms.setSingleStep(100)
        self._silence_ms.setSuffix(" ms")
        self._silence_ms.valueChanged.connect(lambda v: self.setting_changed.emit("silence_timeout_ms", v))
        vad_lay.addWidget(make_row("Silence Timeout", self._silence_ms, "How long to wait through natural pauses before auto-stopping."))

        silero_row = QHBoxLayout()
        self._silero_lbl = QLabel("")
        self._silero_lbl.setObjectName("MutedText")
        self._silero_btn = QPushButton("Download Silero VAD (2.2 MB)")
        self._silero_btn.clicked.connect(self._download_silero)
        silero_row.addWidget(self._silero_lbl, 1)
        silero_row.addWidget(self._silero_btn, 0)
        vad_lay.addLayout(silero_row)
        lay.addWidget(vad_card)

        # Automatic Text Insertion
        ins_card, ins_lay = make_card()
        t3 = QLabel("Automatic Text Insertion")
        t3.setObjectName("SectionTitle")
        ins_lay.addWidget(t3)

        self._ins_strategy = QComboBox()
        self._ins_strategy.addItem("Clipboard Paste (Ctrl+V) — Recommended for all apps", INSERT_CLIPBOARD)
        self._ins_strategy.addItem("Direct Unicode Typing (SendInput)", INSERT_SENDINPUT)
        self._ins_strategy.addItem("Copy to Clipboard Only (No auto-paste)", INSERT_COPY_ONLY)
        self._ins_strategy.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("insertion_strategy", self._ins_strategy.currentData())
        )
        ins_lay.addWidget(make_row("Insertion Strategy", self._ins_strategy, "Works with Chrome, Edge, Word, VS Code, Antigravity IDE, Notepad, WhatsApp, and Discord."))

        self._restore_clip = QCheckBox("Preserve and restore previous clipboard contents after pasting")
        self._restore_clip.toggled.connect(lambda v: self.setting_changed.emit("restore_clipboard", v))
        ins_lay.addWidget(self._restore_clip)

        self._verify_win = QCheckBox("Verify original target window before inserting (prevents wrong-app paste)")
        self._verify_win.toggled.connect(lambda v: self.setting_changed.emit("verify_target_window", v))
        ins_lay.addWidget(self._verify_win)

        self._preview_before = QCheckBox("Preview transcription before inserting")
        self._preview_before.toggled.connect(lambda v: self.setting_changed.emit("preview_before_insert", v))
        ins_lay.addWidget(self._preview_before)

        self._trailing_space = QCheckBox("Append trailing space after inserted text")
        self._trailing_space.toggled.connect(lambda v: self.setting_changed.emit("insert_trailing_space", v))
        ins_lay.addWidget(self._trailing_space)

        self._restore_delay = QSpinBox()
        self._restore_delay.setRange(120, 1200)
        self._restore_delay.setSingleStep(20)
        self._restore_delay.setSuffix(" ms")
        self._restore_delay.valueChanged.connect(lambda v: self.setting_changed.emit("clipboard_restore_delay_ms", v))
        ins_lay.addWidget(make_row("Clipboard Restore Delay", self._restore_delay, "Increase slightly if slow apps miss the paste before restore."))

        lay.addWidget(ins_card)
        lay.addStretch(1)

    def refresh_microphones(self, force_rescan: bool = False) -> None:
        saved = str(self._ctrl.settings.get("microphone_device", ""))
        self._mic_combo.blockSignals(True)
        self._mic_combo.clear()
        self._mic_combo.addItem("System Default Microphone", "")
        mics = list_microphones(refresh=force_rescan)
        selected_idx = 0
        for m in mics:
            label = f"{m.name} ({m.host_api})"
            if m.is_default:
                label += " ★"
            self._mic_combo.addItem(label, f"{m.name} ({m.host_api})")
            if saved and (saved == f"{m.name} ({m.host_api})" or saved == m.name):
                selected_idx = self._mic_combo.count() - 1
        self._mic_combo.setCurrentIndex(selected_idx)
        self._mic_combo.blockSignals(False)

    def _update_silero_status(self) -> None:
        if is_silero_installed():
            self._silero_lbl.setText("Silero VAD ONNX is installed and active (no PyTorch required).")
            self._silero_lbl.setStyleSheet(f"color: {PALETTE['success']}; font-size: 12px;")
            self._silero_btn.setText("Re-download Silero VAD")
        else:
            self._silero_lbl.setText("Using built-in adaptive energy VAD. Download Silero ONNX (~2.2 MB) for neural speech detection.")
            self._silero_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 12px;")
            self._silero_btn.setText("Download Silero VAD (2.2 MB)")

    def _download_silero(self) -> None:
        self._silero_btn.setEnabled(False)
        self._silero_lbl.setText("Downloading Silero VAD ONNX…")

        def _worker() -> None:
            try:
                download_silero_model()
                self._vad_status_sig.emit("Silero VAD ONNX downloaded successfully!", True)
            except Exception as exc:
                self._vad_status_sig.emit(f"Download failed: {exc}", False)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_vad_status(self, msg: str, ok: bool) -> None:
        self._silero_btn.setEnabled(True)
        self._silero_lbl.setText(msg)
        color = PALETTE["success"] if ok else PALETTE["warning"]
        self._silero_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        if ok:
            self._silero_btn.setText("Re-download Silero VAD")

    def load_from_settings(self) -> None:
        s = self._ctrl.settings
        self.refresh_microphones()
        for combo, key in (
            (self._rec_mode, "recording_mode"),
            (self._lang_combo, "language"),
            (self._ins_strategy, "insertion_strategy"),
        ):
            combo.blockSignals(True)
            idx = combo.findData(s.get(key))
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)

        for spin, key in (
            (self._post_roll, "post_roll_ms"),
            (self._max_dur, "max_recording_seconds"),
            (self._silence_ms, "silence_timeout_ms"),
            (self._restore_delay, "clipboard_restore_delay_ms"),
        ):
            spin.blockSignals(True)
            spin.setValue(int(s.get(key, spin.minimum())))
            spin.blockSignals(False)

        for chk, key in (
            (self._sound_cues, "play_sound_cues"),
            (self._vad_enabled, "vad_enabled"),
            (self._auto_silence, "auto_stop_on_silence"),
            (self._restore_clip, "restore_clipboard"),
            (self._verify_win, "verify_target_window"),
            (self._preview_before, "preview_before_insert"),
            (self._trailing_space, "insert_trailing_space"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(s.get(key, False)))
            chk.blockSignals(False)

        self._update_silero_status()

