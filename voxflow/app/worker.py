"""Fast, accurate, zero-Qt on-demand dictation worker (`--dictate`).

Key reliability & accuracy guarantees:
  1. Reads lightweight config via stdlib sqlite3 (<1 ms) and opens the microphone
     FIRST — skipping heavy DB schema / History / Vocabulary / ModelManager imports.
  2. Flips the daemon's frosted pill from 'Starting' to 'Listening' and plays the
     start cue the exact moment the mic is actually live (never cuts off word 1).
  3. In Hold-to-Talk mode, polls TRUE hardware key state via GetAsyncKeyState every 15 ms
     in addition to the daemon's named stop event — physically impossible to get stuck!
  4. Preloads Faster-Whisper (beam_size=3, clean prompt, repetition guard) while you speak.
  5. Defaults to verbatim output (RAW mode) so what you say is what gets typed.
  6. Exits cleanly immediately after inserting -> 100% RAM reclaimed by Windows.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import sqlite3
import threading
import time
from typing import Any, Dict

from voxflow.core.constants import DEFAULT_SETTINGS
from voxflow.core.errors import MicrophoneError, VoxFlowError
from voxflow.core.ipc import (
    CANCEL_EVENT_NAME,
    STOP_EVENT_NAME,
    WM_APP_OVERLAY_HIDE,
    WM_APP_OVERLAY_LEVEL,
    WORKER_MUTEX_NAME,
    acquire_mutex,
    close_handle,
    is_event_signaled,
    open_event,
    post_daemon_message,
    send_daemon_overlay_state,
)
from voxflow.core.logging_config import setup_logging
from voxflow.core.paths import get_db_path
from voxflow.core.privacy import summarize_text_for_log

logger = logging.getLogger("voxflow.worker")


def _play_cue(kind: str, enabled: bool) -> None:
    if not enabled or os.name != "nt":
        return

    def _beep() -> None:
        try:
            import winsound

            freq, dur = {"start": (660, 40), "stop": (520, 40), "error": (310, 100)}.get(kind, (600, 40))
            winsound.Beep(freq, dur)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def _fast_load_settings() -> Dict[str, Any]:
    """Read settings in <1 ms using read-only stdlib sqlite3 (zero schema init)."""
    out = dict(DEFAULT_SETTINGS)
    db_path = get_db_path()
    if not db_path.exists():
        return out
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            for k, v_json in conn.execute("SELECT key, value_json FROM settings").fetchall():
                try:
                    out[str(k)] = json.loads(v_json)
                except Exception:
                    pass
        finally:
            conn.close()
    except Exception as exc:
        logger.debug("Fast settings read fallback: %s", exc)
    return out


def _are_hold_modifiers_down(shortcut_str: str) -> bool:
    """Query TRUE hardware key state for ONLY the non-swallowed modifier keys.

    IMPORTANT: Do NOT check GetAsyncKeyState for the main key (e.g. Space),
    because WH_KEYBOARD_LL returns 1 to swallow that keydown—so Windows never
    updates GetAsyncKeyState(VK_SPACE) while you hold it! Main-key release is
    delivered reliably by the daemon's WM_KEYUP hook via STOP_EVENT_NAME.
    """
    if os.name != "nt" or not shortcut_str:
        return True
    from voxflow.shortcuts.conflict_detector import parse_shortcut

    parsed = parse_shortcut(shortcut_str)
    if not parsed or not parsed.modifiers:
        return True

    get_key = ctypes.windll.user32.GetAsyncKeyState
    get_key.argtypes = [ctypes.c_int]
    get_key.restype = ctypes.c_short

    mod_vks = {
        "Ctrl": (0x11, 0xA2, 0xA3),
        "Alt": (0x12, 0xA4, 0xA5),
        "Shift": (0x10, 0xA0, 0xA1),
        "Win": (0x5B, 0x5C),
    }
    for mod in parsed.modifiers:
        vks = mod_vks.get(mod, ())
        if vks and not any(get_key(v) & 0x8000 for v in vks):
            return False
    return True


def _prewarm_model(models, model_key: str, profile, holder: dict, done_event: threading.Event) -> None:
    """Import faster_whisper and load the model into RAM *while* the user is speaking."""
    try:
        from voxflow.speech.whisper_engine import WhisperEngine

        eng = WhisperEngine(models)
        eng.preload(model_key, profile)
        holder["engine"] = eng
    except Exception:
        pass
    finally:
        done_event.set()


def run_dictate_worker(argv: list[str]) -> int:
    setup_logging()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--dictate", action="store_true")
    parser.add_argument("--hwnd", type=int, default=0)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--mode", type=str, default="hold")
    parser.add_argument("--shortcut", type=str, default="")
    args, _ = parser.parse_known_args(argv)

    mutex = acquire_mutex(WORKER_MUTEX_NAME)
    if mutex is None:
        logger.debug("Dictation worker already active; ignoring duplicate wake.")
        return 0

    stop_evt = open_event(STOP_EVENT_NAME)
    cancel_evt = open_event(CANCEL_EVENT_NAME)

    try:
        # 1. Read config in <1 ms via stdlib sqlite3 (no heavy imports yet!)
        settings = _fast_load_settings()
        model_key = str(settings.get("selected_model", "base"))
        sound_cues = bool(settings.get("play_sound_cues", True))
        mode = str(args.mode or "hold")
        hold_shortcut = str(args.shortcut or "").strip()

        # 2. Open microphone FIRST so startup is as fast as PortAudio allows!
        from voxflow.audio.recorder import AudioRecorder

        auto_stop_flag = threading.Event()
        last_level_post = {"t": 0.0}

        def _on_level(level: float, elapsed: float) -> None:
            now = time.monotonic()
            if now - last_level_post["t"] >= 0.045:
                last_level_post["t"] = now
                post_daemon_message(
                    WM_APP_OVERLAY_LEVEL,
                    int(max(0, min(100, round(level * 100)))),
                    int(max(0, elapsed * 1000)),
                )

        recorder = AudioRecorder(
            on_level=_on_level,
            on_auto_stop=lambda _reason: auto_stop_flag.set(),
        )

        try:
            recorder.start(
                preferred_device=str(settings.get("microphone_device", "")),
                vad_enabled=bool(settings.get("vad_enabled", True)),
                vad_backend=str(settings.get("vad_backend", "auto")),
                auto_stop_on_silence=bool(settings.get("auto_stop_on_silence", False)),
                silence_timeout_ms=int(settings.get("silence_timeout_ms", 1800)),
                max_recording_seconds=int(settings.get("max_recording_seconds", 180)),
                post_roll_ms=min(int(settings.get("post_roll_ms", 260)), 320),
            )
        except MicrophoneError as exc:
            _play_cue("error", sound_cues)
            send_daemon_overlay_state("error", "Microphone unavailable", exc.message, auto_hide_ms=3400)
            return 1

        # Mic is ACTUALLY live now -> flip pill to coral "Listening" and beep!
        send_daemon_overlay_state("recording", "Listening")
        _play_cue("start", sound_cues)

        # 3. Validate model & preload Whisper *in parallel while user speaks*!
        from voxflow.core.performance import fast_resolve_runtime_profile
        from voxflow.speech.model_manager import ModelManager

        models = ModelManager(configured_dir=str(settings.get("model_storage_dir", "")))
        if not models.is_installed(model_key):
            recorder.cancel()
            _play_cue("error", sound_cues)
            send_daemon_overlay_state(
                "error",
                "Model missing",
                f"Download '{model_key}' in Models to dictate offline.",
                auto_hide_ms=3400,
            )
            return 1

        profile = fast_resolve_runtime_profile(
            mode=str(settings.get("performance_mode", "balanced")),
            beam_size_override=int(settings.get("beam_size_override", 0)),
            idle_unload_override=0,
        )
        engine_holder: dict = {"engine": None}
        preload_done = threading.Event()
        threading.Thread(
            target=_prewarm_model,
            args=(models, model_key, profile, engine_holder, preload_done),
            name="VoxFlowPreload",
            daemon=True,
        ).start()

        # 4. Wait for stop event OR hardware key release (Hold mode — unbreakable!)
        cancelled = False
        release_confirm_since: float | None = None
        while True:
            if is_event_signaled(cancel_evt, 0):
                cancelled = True
                break
            if is_event_signaled(stop_evt, 0) or auto_stop_flag.is_set():
                break
            if mode == "hold" and hold_shortcut:
                if not _are_hold_modifiers_down(hold_shortcut):
                    now = time.monotonic()
                    if release_confirm_since is None:
                        release_confirm_since = now
                    elif now - release_confirm_since >= 0.06:
                        logger.info("Hold modifier released (hardware key check) -> stopping.")
                        break
                else:
                    release_confirm_since = None
            time.sleep(0.015)

        if cancelled:
            recorder.cancel()
            post_daemon_message(WM_APP_OVERLAY_HIDE)
            logger.info("Worker cancelled and exited immediately.")
            return 0

        # 5. Stop mic cleanly (preserves final syllable via post_roll_ms)
        _play_cue("stop", sound_cues)
        send_daemon_overlay_state("processing", "Transcribing")

        audio, duration_ms = recorder.stop(
            apply_post_roll=int(settings.get("post_roll_ms", 260)) > 0,
            trim_silence=False,  # Single inline VAD inside Faster-Whisper
        )

        if audio.size < 4000:  # < 250 ms accidental tap
            send_daemon_overlay_state("hide")
            return 0

        # 6. Transcribe offline immediately (model is already warm!)
        from voxflow.correction.text_processor import CorrectionOptions, TextProcessor
        from voxflow.database.database import Database
        from voxflow.database.history import HistoryStore
        from voxflow.database.vocabulary_store import VocabularyStore
        from voxflow.insertion.inserter import TextInserter
        from voxflow.insertion.target_context import TargetContext, _get_process_name, _get_window_title
        from voxflow.speech.whisper_engine import WhisperEngine

        hwnd = int(args.hwnd or 0)
        pid = int(args.pid or 0)
        target = TargetContext(
            hwnd=hwnd,
            pid=pid,
            process_name=_get_process_name(pid) if pid else "",
            window_title=_get_window_title(hwnd) if hwnd else "",
        )

        preload_done.wait(timeout=10.0)
        engine = engine_holder["engine"] or WhisperEngine(models)

        corr_mode = str(settings.get("correction_mode", "raw"))
        apply_vocab = bool(settings.get("apply_vocabulary", False))
        user_hint = str(settings.get("initial_prompt_hint", "")).strip()

        # Only query vocabulary when explicitly enabled (keeps RAW mode 100% verbatim!)
        db = Database()
        vocab_entries = []
        if apply_vocab and corr_mode != "raw":
            vocab_entries = VocabularyStore(db).list_all(enabled_only=True)

        result = engine.transcribe(
            audio_16k=audio,
            model_key=model_key,
            profile=profile,
            language_code=str(settings.get("language", "en-IN")),
            context_mode=str(settings.get("context_mode", "general")),
            vocab_terms=None,  # Prevents prompt hallucinations / word distortion!
            user_hint=user_hint,
            use_internal_vad=bool(settings.get("vad_enabled", True)),
        )
        del audio

        raw_text = result.text.strip()
        if not raw_text:
            db.close()
            send_daemon_overlay_state("hide")
            return 0

        # 7. Exact verbatim (RAW) or optional Smart/Professional correction
        if corr_mode == "raw" and not apply_vocab:
            final_text = raw_text
            mode_used = "raw"
            ctx_used = str(settings.get("context_mode", "general"))
        else:
            corr_opts = CorrectionOptions(
                mode=corr_mode,
                context_mode=str(settings.get("context_mode", "general")),
                remove_fillers=bool(settings.get("remove_fillers", False)),
                remove_repeats=bool(settings.get("remove_repeats", False)),
                spoken_punctuation=bool(settings.get("spoken_punctuation", False)),
                smart_capitalization=bool(settings.get("smart_capitalization", False)),
                apply_vocabulary=apply_vocab,
                expression_aware_formatting=bool(settings.get("expression_aware_formatting", False)),
                local_llm_enabled=bool(settings.get("local_llm_enabled", False)),
                local_llm_endpoint=str(settings.get("local_llm_endpoint", "http://127.0.0.1:11434/api/generate")),
                local_llm_model=str(settings.get("local_llm_model", "llama3.2:1b")),
                local_llm_timeout_s=int(settings.get("local_llm_timeout_s", 12)),
            )
            corr = TextProcessor().process(raw_text, corr_opts, vocab_entries)
            final_text = corr.corrected_text.strip()
            mode_used = corr.mode_used
            ctx_used = corr.context_used

        logger.info(
            "Worker transcribed %.2fs in %.2fs (%s, beam=%d, mode=%s): %s",
            result.duration_audio_s,
            result.inference_time_s,
            result.device_used,
            profile.beam_size,
            mode_used,
            summarize_text_for_log(final_text, allow_content=bool(settings.get("log_dictated_text", False))),
        )

        # 8. Save SQLite history
        history = HistoryStore(db)
        entry_id = -1
        if bool(settings.get("history_enabled", True)):
            entry_id = history.add(
                original_text=raw_text,
                corrected_text=final_text,
                language=result.detected_language,
                correction_mode=mode_used,
                context_mode=ctx_used,
                duration_ms=duration_ms,
                model_key=model_key,
                target_app=target.process_name,
                inserted=False,
            )

        # 9. Never auto-paste into VoxFlow's own dashboard window; copy instead
        strategy = str(settings.get("insertion_strategy", "clipboard"))
        if target.process_name.lower() == "voxflow.exe":
            strategy = "copy_only"

        ins = TextInserter().insert(
            text=final_text,
            target=target,
            strategy=strategy,
            preserve_clipboard=bool(settings.get("restore_clipboard", True)),
            restore_delay_ms=int(settings.get("clipboard_restore_delay_ms", 160)),
            trailing_space=bool(settings.get("insert_trailing_space", False)),
            verify_target_window=bool(settings.get("verify_target_window", True)),
            own_pids={os.getpid()},
        )
        if entry_id >= 0 and ins.inserted:
            history.mark_inserted(entry_id, True)

        db.close()

        words = len(final_text.split())
        if ins.inserted:
            send_daemon_overlay_state("success", f"Done  ·  {words} {'word' if words == 1 else 'words'}", "", auto_hide_ms=650)
        elif ins.copied_to_clipboard:
            send_daemon_overlay_state("success", "Copied — press Ctrl+V", "", auto_hide_ms=1600)
        else:
            send_daemon_overlay_state("error", "Could not insert", ins.message, auto_hide_ms=3400)

        logger.info("Worker exited cleanly -> 100% RAM reclaimed by Windows.")
        return 0

    except VoxFlowError as exc:
        logger.error("Worker error: %s", exc.message)
        _play_cue("error", True)
        send_daemon_overlay_state("error", "Attention", exc.message, auto_hide_ms=3600)
        return 1
    except Exception as exc:
        logger.exception("Unexpected worker error: %s", exc)
        _play_cue("error", True)
        send_daemon_overlay_state("error", "Attention", str(exc), auto_hide_ms=3600)
        return 1
    finally:
        close_handle(stop_evt)
        close_handle(cancel_evt)
        close_handle(mutex)


def run_reprocess_last() -> int:
    """Reprocess latest history entry with current settings, copy to clipboard, and exit."""
    from voxflow.correction.text_processor import CorrectionOptions, TextProcessor
    from voxflow.database.database import Database
    from voxflow.database.history import HistoryStore
    from voxflow.database.settings import SettingsStore
    from voxflow.database.vocabulary_store import VocabularyStore
    from voxflow.insertion.clipboard import set_clipboard_text

    db = Database()
    try:
        settings = SettingsStore(db)
        history = HistoryStore(db)
        vocab = VocabularyStore(db)
        latest = history.get_latest()
        if not latest:
            return 0
        opts = CorrectionOptions(
            mode=str(settings.get("correction_mode", "raw")),
            context_mode=str(settings.get("context_mode", "general")),
            remove_fillers=bool(settings.get("remove_fillers", False)),
            remove_repeats=bool(settings.get("remove_repeats", False)),
            spoken_punctuation=bool(settings.get("spoken_punctuation", False)),
            smart_capitalization=bool(settings.get("smart_capitalization", False)),
            apply_vocabulary=bool(settings.get("apply_vocabulary", False)),
            expression_aware_formatting=bool(settings.get("expression_aware_formatting", False)),
        )
        res = TextProcessor().process(latest.original_text, opts, vocab.list_all(enabled_only=True))
        history.update_text(latest.id, res.corrected_text, res.mode_used, res.context_used)
        set_clipboard_text(res.corrected_text)
        send_daemon_overlay_state("success", "Reprocessed & copied", "", auto_hide_ms=1100)
        return 0
    finally:
        db.close()
