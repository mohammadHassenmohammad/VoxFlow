"""Core runtime controller linking hotkeys, audio, Whisper, correction, insertion, UI, and tray."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Optional

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from voxflow.audio.recorder import AudioRecorder
from voxflow.core.constants import (
    ACTION_CANCEL,
    ACTION_OPEN_APP,
    ACTION_OPEN_SETTINGS,
    ACTION_REPROCESS,
    ACTION_START,
    ACTION_STOP,
    ACTION_TOGGLE,
    RECORDING_MODE_HOLD,
    RECORDING_MODE_TOGGLE,
)
from voxflow.core.errors import MicrophoneError, VoxFlowError
from voxflow.core.hardware_detection import detect_hardware
from voxflow.core.performance import resolve_runtime_profile
from voxflow.core.privacy import summarize_text_for_log
from voxflow.correction.text_processor import CorrectionOptions, TextProcessor
from voxflow.database.database import Database
from voxflow.database.history import HistoryStore
from voxflow.database.settings import SettingsStore
from voxflow.database.vocabulary_store import VocabularyStore
from voxflow.insertion.clipboard import set_clipboard_text
from voxflow.insertion.inserter import TextInserter
from voxflow.insertion.target_context import TargetContext, capture_foreground_context
from voxflow.shortcuts.shortcut_manager import ShortcutManager
from voxflow.speech.model_manager import ModelManager
from voxflow.speech.whisper_engine import WhisperEngine
from voxflow.ui.overlay import FloatingOverlay

logger = logging.getLogger("voxflow.controller")


def _play_cue(kind: str, enabled: bool) -> None:
    """Play a soft, non-blocking audio cue using Windows built-in winsound."""
    if not enabled or os.name != "nt":
        return

    def _beep() -> None:
        try:
            import winsound

            if kind == "start":
                winsound.Beep(660, 55)
            elif kind == "stop":
                winsound.Beep(520, 55)
            elif kind == "error":
                winsound.Beep(310, 120)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


class _PreviewDialog(QDialog):
    """Optional confirmation dialog shown before inserting text."""

    def __init__(self, text: str, target_label: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preview Before Insertion")
        self.setMinimumSize(460, 220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        lbl = QLabel(f"Target window: <b>{target_label or 'Active app'}</b>")
        lay.addWidget(lbl)
        self.editor = QPlainTextEdit(text)
        lay.addWidget(self.editor, 1)
        row = QHBoxLayout()
        copy_btn = QPushButton("Copy Only")
        copy_btn.clicked.connect(lambda: self.done(2))
        cancel_btn = QPushButton("Discard")
        cancel_btn.clicked.connect(lambda: self.done(0))
        insert_btn = QPushButton("Insert Text")
        insert_btn.setObjectName("PrimaryButton")
        insert_btn.clicked.connect(lambda: self.done(1))
        row.addWidget(copy_btn)
        row.addStretch(1)
        row.addWidget(cancel_btn)
        row.addWidget(insert_btn)
        lay.addLayout(row)


class VoxFlowController(QObject):
    """Central thread-safe orchestrator emitting UI-thread Qt signals."""

    state_changed = Signal(str, str)  # (state, detail)
    open_window_requested = Signal()
    open_settings_requested = Signal()
    history_updated = Signal()
    shortcuts_updated = Signal()
    toast_error = Signal(str, str)  # (title, message)
    _level_sig = Signal(float, float)
    _show_recording_sig = Signal(str)
    _show_processing_sig = Signal(str)
    _show_success_sig = Signal(str, str, bool)
    _show_error_sig = Signal(str, str)
    _preview_sig = Signal(str, object, int, str, str, int)  # text, target, entry_id, orig, lang, dur_ms
    _hotkey_press_sig = Signal(str)
    _hotkey_release_sig = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.db = Database()
        self.settings = SettingsStore(self.db)
        self.history = HistoryStore(self.db)
        self.vocabulary = VocabularyStore(self.db)

        # Auto-prune old history if configured
        auto_days = int(self.settings.get("auto_clear_history_days", 0) or 0)
        if auto_days > 0:
            self.history.prune_older_than_days(auto_days)

        configured_models_dir = str(self.settings.get("model_storage_dir", ""))
        self.models = ModelManager(configured_dir=configured_models_dir)
        self.whisper = WhisperEngine(self.models)
        self.processor = TextProcessor()
        self.inserter = TextInserter()

        self._active_target: Optional[TargetContext] = None
        self._processing = False
        self._state_lock = threading.RLock()
        self._own_pid = os.getpid()
        self._hold_active = False

        self.recorder = AudioRecorder(
            on_level=lambda lvl, elapsed: self._level_sig.emit(lvl, elapsed),
            on_auto_stop=lambda reason: self.stop_dictation(reason=reason),
        )

        self.overlay = FloatingOverlay()
        self.overlay.stop_requested.connect(lambda: self.stop_dictation(reason="overlay_stop"))
        self.overlay.cancel_requested.connect(self.cancel_dictation)
        self.overlay.copy_requested.connect(self.copy_to_clipboard)
        self.overlay.position_changed.connect(self._on_overlay_moved)

        self.shortcuts = ShortcutManager(
            settings=self.settings,
            on_action_press=lambda action: self._hotkey_press_sig.emit(action),
            on_action_release=lambda action: self._hotkey_release_sig.emit(action),
            is_recording_provider=lambda: self.recorder.is_recording or self._processing,
        )

        # Wire UI-thread signal handlers
        self._level_sig.connect(self.overlay.update_level)
        self._show_recording_sig.connect(self._ui_show_recording)
        self._show_processing_sig.connect(self._ui_show_processing)
        self._show_success_sig.connect(self._ui_show_success)
        self._show_error_sig.connect(self._ui_show_error)
        self._preview_sig.connect(self._ui_preview_and_insert)
        self._hotkey_press_sig.connect(self._handle_hotkey_press)
        self._hotkey_release_sig.connect(self._handle_hotkey_release)

        self.settings.subscribe(self._on_setting_changed)
        self._apply_overlay_config()

        # Lightweight periodic poll (adapts to Battery Saver / Balanced / Performance)
        self.metrics_timer = QTimer(self)
        self._update_poll_interval()

    def start_background_services(self) -> bool:
        """Install the global hotkey hook and start the metrics timer."""
        ok = self.shortcuts.start()
        if not ok and os.name == "nt":
            self.toast_error.emit(
                "Global Hotkeys",
                "Could not install the Windows keyboard hook. You can still start dictation from the tray or dashboard.",
            )
        self.metrics_timer.start()
        return ok

    def shutdown(self) -> None:
        """Cleanly release microphone, global hook, speech model, timers, and SQLite."""
        self.metrics_timer.stop()
        try:
            self.recorder.cancel()
        except Exception:
            pass
        self.shortcuts.stop()
        self.whisper.unload()
        self.overlay.hide()
        self.db.close()

    def _update_poll_interval(self) -> None:
        hw = detect_hardware(force_refresh=False)
        profile = resolve_runtime_profile(str(self.settings.get("performance_mode", "balanced")), hw=hw)
        self.metrics_timer.setInterval(profile.dashboard_poll_ms)

    def _apply_overlay_config(self) -> None:
        hw = detect_hardware(force_refresh=False)
        profile = resolve_runtime_profile(str(self.settings.get("performance_mode", "balanced")), hw=hw)
        self.overlay.configure(
            always_on_top=bool(self.settings.get("overlay_always_on_top", True)),
            position_mode=str(self.settings.get("overlay_position", "bottom_center")),
            custom_x=int(self.settings.get("overlay_custom_x", -1)),
            custom_y=int(self.settings.get("overlay_custom_y", -1)),
            animations_enabled=profile.animations_enabled,
        )

    def _on_overlay_moved(self, x: int, y: int) -> None:
        self.settings.update_many(
            {"overlay_position": "custom", "overlay_custom_x": x, "overlay_custom_y": y},
            notify=False,
        )

    def _on_setting_changed(self, key: str, value) -> None:
        if key in ("overlay_always_on_top", "overlay_position", "performance_mode"):
            self._apply_overlay_config()
        if key == "performance_mode":
            self._update_poll_interval()

    def preview_overlay(self) -> None:
        self._apply_overlay_config()
        self.overlay.show_success("Overlay Preview", "Drag me anywhere you like on screen.", show_copy=False, auto_hide_ms=3500)

    def notify_shortcuts_updated(self) -> None:
        self.shortcuts_updated.emit()

    # ── Global Hotkey Handlers (UI Thread) ────────────────────────────────

    def _handle_hotkey_press(self, action: str) -> None:
        mode = str(self.settings.get("recording_mode", RECORDING_MODE_HOLD))
        if action == ACTION_OPEN_APP:
            self.open_window_requested.emit()
        elif action == ACTION_OPEN_SETTINGS:
            self.open_settings_requested.emit()
        elif action == ACTION_CANCEL:
            self.cancel_dictation()
        elif action == ACTION_STOP:
            self.stop_dictation(reason="hotkey_stop")
        elif action == ACTION_REPROCESS:
            self.reprocess_latest_to_clipboard()
        elif action == ACTION_TOGGLE:
            self.toggle_dictation()
        elif action == ACTION_START:
            if mode == RECORDING_MODE_HOLD:
                self._hold_active = True
                self.start_dictation()
            else:
                self.toggle_dictation()

    def _handle_hotkey_release(self, action: str) -> None:
        mode = str(self.settings.get("recording_mode", RECORDING_MODE_HOLD))
        if action == ACTION_START and mode == RECORDING_MODE_HOLD and self._hold_active:
            self._hold_active = False
            self.stop_dictation(reason="hold_release")

    # ── Dictation Lifecycle ───────────────────────────────────────────────

    def toggle_dictation(self) -> None:
        if self.recorder.is_recording:
            self.stop_dictation(reason="toggle")
        elif not self._processing:
            self.start_dictation()

    def start_dictation(self) -> None:
        with self._state_lock:
            if self.recorder.is_recording or self._processing:
                return

        model_key = str(self.settings.get("selected_model", "base"))
        if not self.models.is_installed(model_key):
            msg = f"Speech model '{model_key}' is not installed. Open Model Manager to download it."
            self._show_error_sig.emit(msg, "")
            self.state_changed.emit("error", "Model missing")
            _play_cue("error", bool(self.settings.get("play_sound_cues", True)))
            return

        # Capture the user's active target window BEFORE recording begins
        target = capture_foreground_context()
        self._active_target = target

        try:
            self.recorder.start(
                preferred_device=str(self.settings.get("microphone_device", "")),
                vad_enabled=bool(self.settings.get("vad_enabled", True)),
                vad_backend=str(self.settings.get("vad_backend", "auto")),
                auto_stop_on_silence=bool(self.settings.get("auto_stop_on_silence", False)),
                silence_timeout_ms=int(self.settings.get("silence_timeout_ms", 1800)),
                max_recording_seconds=int(self.settings.get("max_recording_seconds", 180)),
                post_roll_ms=int(self.settings.get("post_roll_ms", 350)),
            )
        except MicrophoneError as exc:
            self._hold_active = False
            detail = f"{exc.message}\n{exc.hint}" if exc.hint else exc.message
            self._show_error_sig.emit(detail, "")
            self.state_changed.emit("error", "Microphone unavailable")
            _play_cue("error", bool(self.settings.get("play_sound_cues", True)))
            return

        _play_cue("start", bool(self.settings.get("play_sound_cues", True)))
        target_label = target.process_name if target.pid != self._own_pid else ""
        self._show_recording_sig.emit(target_label)
        self.state_changed.emit("recording", f"Listening ({target_label or 'active app'})")

    def stop_dictation(self, reason: str = "user") -> None:
        with self._state_lock:
            if not self.recorder.is_recording or self._processing:
                return
            self._processing = True
            self._hold_active = False
            target = self._active_target or TargetContext(0, 0, "", "")

        _play_cue("stop", bool(self.settings.get("play_sound_cues", True)))
        self._show_processing_sig.emit("Transcribing offline…")
        self.state_changed.emit("processing", "Transcribing offline…")

        threading.Thread(
            target=self._process_pipeline,
            args=(target,),
            name="VoxFlowTranscribePipeline",
            daemon=True,
        ).start()

    def cancel_dictation(self) -> None:
        if self.recorder.is_recording:
            self.recorder.cancel()
        self._hold_active = False
        self._active_target = None
        if self.overlay.isVisible():
            self.overlay.hide()
        self.state_changed.emit("idle", "Ready")

    def _process_pipeline(self, target: TargetContext) -> None:
        audio: Optional[np.ndarray] = None
        try:
            apply_post = bool(self.settings.get("post_roll_ms", 350)) > 0
            trim_sil = bool(self.settings.get("vad_enabled", True))
            audio, duration_ms = self.recorder.stop(
                apply_post_roll=apply_post,
                trim_silence=trim_sil,
            )

            if audio.size < 1600:
                self._show_success_sig.emit("No speech detected", "", False)
                self.state_changed.emit("idle", "Ready")
                return

            s = self.settings
            model_key = str(s.get("selected_model", "base"))
            hw = detect_hardware(force_refresh=False)
            profile = resolve_runtime_profile(
                mode=str(s.get("performance_mode", "balanced")),
                hw=hw,
                beam_size_override=int(s.get("beam_size_override", 0)),
                idle_unload_override=int(s.get("model_idle_unload_seconds", -1)),
            )

            vocab_entries = self.vocabulary.list_all(enabled_only=True)
            vocab_hints = self.vocabulary.get_prompt_hints(max_terms=35)

            result = self.whisper.transcribe(
                audio_16k=audio,
                model_key=model_key,
                profile=profile,
                language_code=str(s.get("language", "en-IN")),
                context_mode=str(s.get("context_mode", "general")),
                vocab_terms=vocab_hints,
                user_hint=str(s.get("initial_prompt_hint", "")),
                use_internal_vad=bool(s.get("vad_enabled", True)),
            )

            # Free raw audio memory immediately after transcription
            del audio
            audio = None

            if not result.text.strip():
                self._show_success_sig.emit("No speech detected", "", False)
                self.state_changed.emit("idle", "Ready")
                return

            if result.fallback_warning:
                logger.warning(result.fallback_warning)

            # Apply intelligent text correction
            self._show_processing_sig.emit("Polishing text…")
            corr_opts = CorrectionOptions(
                mode=str(s.get("correction_mode", "smart")),
                context_mode=str(s.get("context_mode", "general")),
                remove_fillers=bool(s.get("remove_fillers", True)),
                remove_repeats=bool(s.get("remove_repeats", True)),
                spoken_punctuation=bool(s.get("spoken_punctuation", True)),
                smart_capitalization=bool(s.get("smart_capitalization", True)),
                apply_vocabulary=bool(s.get("apply_vocabulary", True)),
                expression_aware_formatting=bool(s.get("expression_aware_formatting", True)),
                local_llm_enabled=bool(s.get("local_llm_enabled", False)),
                local_llm_endpoint=str(s.get("local_llm_endpoint", "http://127.0.0.1:11434/api/generate")),
                local_llm_model=str(s.get("local_llm_model", "llama3.2:1b")),
                local_llm_timeout_s=int(s.get("local_llm_timeout_s", 12)),
            )
            corr = self.processor.process(result.text, corr_opts, vocab_entries)
            final_text = corr.corrected_text.strip()

            allow_log_text = bool(s.get("log_dictated_text", False))
            logger.info(
                "Dictation complete (%s, %.2fs infer): %s",
                result.device_used,
                result.inference_time_s,
                summarize_text_for_log(final_text, allow_content=allow_log_text),
            )

            # Save to SQLite history if enabled
            entry_id = -1
            if bool(s.get("history_enabled", True)):
                entry_id = self.history.add(
                    original_text=result.text,
                    corrected_text=final_text,
                    language=result.detected_language,
                    correction_mode=corr.mode_used,
                    context_mode=corr.context_used,
                    duration_ms=duration_ms,
                    model_key=model_key,
                    target_app=target.process_name,
                    inserted=False,
                )
                self.history_updated.emit()

            # Preview-before-insert path
            if bool(s.get("preview_before_insert", False)):
                self._preview_sig.emit(final_text, target, entry_id, result.text, result.detected_language, duration_ms)
                return

            # Automatic Windows insertion with clipboard preservation
            self._insert_and_report(final_text, target, entry_id)

        except VoxFlowError as exc:
            logger.error("VoxFlow error during dictation: %s", exc.message)
            detail = f"{exc.message}\n{exc.hint}" if exc.hint else exc.message
            self._show_error_sig.emit(detail, "")
            self.state_changed.emit("error", exc.message)
            _play_cue("error", bool(self.settings.get("play_sound_cues", True)))
        except Exception as exc:
            logger.exception("Unexpected dictation failure: %s", exc)
            self._show_error_sig.emit(f"Unexpected error: {exc}", "")
            self.state_changed.emit("error", "Transcription failed")
            _play_cue("error", bool(self.settings.get("play_sound_cues", True)))
        finally:
            if audio is not None:
                del audio
            with self._state_lock:
                self._processing = False

    def _insert_and_report(self, text: str, target: TargetContext, entry_id: int) -> None:
        s = self.settings
        ins = self.inserter.insert(
            text=text,
            target=target,
            strategy=str(s.get("insertion_strategy", "clipboard")),
            preserve_clipboard=bool(s.get("restore_clipboard", True)),
            restore_delay_ms=int(s.get("clipboard_restore_delay_ms", 220)),
            trailing_space=bool(s.get("insert_trailing_space", False)),
            verify_target_window=bool(s.get("verify_target_window", True)),
            own_pids={self._own_pid},
        )
        if entry_id >= 0 and ins.inserted:
            self.history.mark_inserted(entry_id, True)
            self.history_updated.emit()

        if ins.inserted:
            self._show_success_sig.emit(f"Inserted ({len(text.split())} words)", text, False)
            self.state_changed.emit("idle", "Ready")
        elif ins.copied_to_clipboard:
            self._show_success_sig.emit("Copied to clipboard", text, True)
            self.state_changed.emit("idle", "Copied — press Ctrl+V")
        else:
            # Never lose completed transcription!
            self._show_error_sig.emit(ins.message, text)
            self.state_changed.emit("error", "Insertion blocked — Copy available")

    def _ui_preview_and_insert(
        self,
        text: str,
        target: TargetContext,
        entry_id: int,
        orig: str,
        lang: str,
        dur_ms: int,
    ) -> None:
        self.overlay.hide()
        dlg = _PreviewDialog(text, target.display_name)
        res = dlg.exec()
        edited = dlg.editor.toPlainText().strip()
        if res == 1 and edited:
            if entry_id >= 0 and edited != text:
                self.history.update_text(entry_id, edited)
                self.history_updated.emit()
            threading.Thread(
                target=self._insert_and_report,
                args=(edited, target, entry_id),
                daemon=True,
            ).start()
        elif res == 2 and edited:
            self.copy_to_clipboard(edited)
            self._show_success_sig.emit("Copied to clipboard", edited, False)
            self.state_changed.emit("idle", "Ready")
        else:
            self.state_changed.emit("idle", "Ready")

    # ── Helpers for UI / History ──────────────────────────────────────────

    def copy_to_clipboard(self, text: str) -> None:
        if not text:
            return
        try:
            set_clipboard_text(text)
            logger.info("Copied %d chars to clipboard.", len(text))
        except Exception as exc:
            self.toast_error.emit("Clipboard Error", str(exc))

    def reprocess_entry(self, entry_id: int, mode: str | None = None) -> Optional[str]:
        entry = self.history.get(entry_id)
        if not entry:
            return None
        s = self.settings
        corr_opts = CorrectionOptions(
            mode=mode or str(s.get("correction_mode", "smart")),
            context_mode=str(s.get("context_mode", "general")),
            remove_fillers=bool(s.get("remove_fillers", True)),
            remove_repeats=bool(s.get("remove_repeats", True)),
            spoken_punctuation=bool(s.get("spoken_punctuation", True)),
            smart_capitalization=bool(s.get("smart_capitalization", True)),
            apply_vocabulary=bool(s.get("apply_vocabulary", True)),
            expression_aware_formatting=bool(s.get("expression_aware_formatting", True)),
            local_llm_enabled=bool(s.get("local_llm_enabled", False)),
            local_llm_endpoint=str(s.get("local_llm_endpoint", "http://127.0.0.1:11434/api/generate")),
            local_llm_model=str(s.get("local_llm_model", "llama3.2:1b")),
            local_llm_timeout_s=int(s.get("local_llm_timeout_s", 12)),
        )
        vocab = self.vocabulary.list_all(enabled_only=True)
        res = self.processor.process(entry.original_text, corr_opts, vocab)
        self.history.update_text(entry.id, res.corrected_text, res.mode_used, res.context_used)
        self.history_updated.emit()
        return res.corrected_text

    def reprocess_latest_to_clipboard(self) -> None:
        latest = self.history.get_latest()
        if not latest:
            self._show_error_sig.emit("No previous transcription found to reprocess.", "")
            return
        updated = self.reprocess_entry(latest.id)
        if updated:
            self.copy_to_clipboard(updated)
            self._show_success_sig.emit("Reprocessed & copied", updated, True)

    # ── Overlay UI Slots ──────────────────────────────────────────────────

    def _ui_show_recording(self, target_hint: str) -> None:
        if bool(self.settings.get("overlay_enabled", True)):
            self._apply_overlay_config()
            self.overlay.show_recording(target_hint)

    def _ui_show_processing(self, label: str) -> None:
        if bool(self.settings.get("overlay_enabled", True)):
            self.overlay.show_processing(label)

    def _ui_show_success(self, msg: str, preview: str, show_copy: bool) -> None:
        if bool(self.settings.get("overlay_enabled", True)):
            self.overlay.show_success(msg, preview_text=preview, show_copy=show_copy)

    def _ui_show_error(self, msg: str, copy_text: str) -> None:
        if bool(self.settings.get("overlay_enabled", True)):
            self.overlay.show_error(msg, copy_text=copy_text)
        elif bool(self.settings.get("show_notifications", True)):
            self.toast_error.emit("VoxFlow", msg)

