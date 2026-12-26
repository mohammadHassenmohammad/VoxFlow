"""Lazy-loaded Faster-Whisper offline speech recognition engine.

Features:
  - Strictly offline inference from locally installed model directory.
  - Lazy loading on first dictation (keeps startup RAM/battery tiny!).
  - Idle auto-unload timer to release RAM/VRAM in Battery Saver / Balanced modes.
  - Safe CUDA initialization with automatic CPU int8 fallback and honest status reporting.
  - Filters Whisper silence hallucinations so empty pauses produce no junk text.
"""

from __future__ import annotations

import gc
import logging
import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

from voxflow.core.errors import (
    CudaInitError,
    InsufficientMemoryError,
    ModelMissingError,
    TranscriptionError,
)
from voxflow.core.hardware_detection import detect_hardware
from voxflow.core.performance import RuntimeProfile
from voxflow.speech.language_manager import build_initial_prompt, resolve_whisper_language
from voxflow.speech.model_manager import ModelManager

logger = logging.getLogger("voxflow.whisper")

# Common Whisper hallucinations produced on near-silent clips
_SILENCE_HALLUCINATIONS = {
    "thank you.",
    "thank you for watching.",
    "thanks for watching.",
    "thank you for watching!",
    "subtitles by the amara.org community",
    "you",
    "bye.",
    "bye-bye.",
    "mbc",
}


@dataclass
class TranscriptionResult:
    """Actual output returned by Faster-Whisper."""

    text: str
    detected_language: str
    language_probability: float
    duration_audio_s: float
    inference_time_s: float
    device_used: str
    compute_type_used: str
    model_key: str
    fallback_warning: str = ""


class WhisperEngine:
    """Thread-safe lazy loader and transcriber around faster_whisper.WhisperModel."""

    def __init__(self, model_manager: ModelManager) -> None:
        self._model_manager = model_manager
        self._lock = threading.RLock()
        self._model = None
        self._loaded_key: str = ""
        self._loaded_device: str = ""
        self._loaded_compute_type: str = ""
        self._last_used: float = 0.0
        self._fallback_warning: str = ""
        self._unload_timer: Optional[threading.Timer] = None

    @property
    def is_loaded(self) -> bool:
        with self._lock:
            return self._model is not None

    @property
    def loaded_info(self) -> dict[str, str]:
        with self._lock:
            return {
                "model_key": self._loaded_key,
                "device": self._loaded_device,
                "compute_type": self._loaded_compute_type,
                "warning": self._fallback_warning,
            }

    def unload(self) -> None:
        """Release loaded Whisper model and free CPU/GPU memory."""
        with self._lock:
            if self._unload_timer is not None:
                self._unload_timer.cancel()
                self._unload_timer = None
            if self._model is None:
                return
            logger.info("Unloading speech model '%s' (%s) to free memory.", self._loaded_key, self._loaded_device)
            self._model = None
            self._loaded_key = ""
            self._loaded_device = ""
            self._loaded_compute_type = ""
        gc.collect()
        try:
            from voxflow.core.ipc import trim_process_working_set

            trim_process_working_set()
        except Exception:
            pass

    def _schedule_idle_unload(self, idle_seconds: int) -> None:
        with self._lock:
            if self._unload_timer is not None:
                self._unload_timer.cancel()
                self._unload_timer = None
            if idle_seconds <= 0:
                return
            timer = threading.Timer(float(idle_seconds), self._check_idle_unload, args=(idle_seconds,))
            timer.daemon = True
            self._unload_timer = timer
            timer.start()

    def _check_idle_unload(self, idle_seconds: int) -> None:
        with self._lock:
            if self._model is None:
                return
            if time.monotonic() - self._last_used >= idle_seconds - 1:
                self.unload()

    def preload(self, model_key: str, profile: RuntimeProfile) -> None:
        """Load the model proactively (e.g. while the user is speaking) so transcription starts instantly."""
        try:
            self._load_model(model_key, profile)
        except Exception as exc:
            logger.debug("Preload skipped: %s", exc)

    def _load_model(self, model_key: str, profile: RuntimeProfile) -> None:
        """Load the requested model if not already resident with the same config."""
        if not self._model_manager.is_installed(model_key):
            raise ModelMissingError(model_key)

        model_dir = self._model_manager.get_model_path(model_key)
        desired_device = profile.device
        desired_compute = profile.compute_type

        with self._lock:
            if (
                self._model is not None
                and self._loaded_key == model_key
                and self._loaded_device == desired_device
                and self._loaded_compute_type == desired_compute
            ):
                return
            # Unload previous model cleanly before allocating new one
            if self._model is not None:
                self.unload()

        # Quick available RAM sanity check
        hw = detect_hardware(force_refresh=False)
        if hw.ram_available_mb < 350 and desired_device == "cpu":
            raise InsufficientMemoryError(
                f"Only {hw.ram_available_mb} MB RAM available to load model '{model_key}'."
            )

        from faster_whisper import WhisperModel

        self._fallback_warning = ""
        try:
            t0 = time.perf_counter()
            model = WhisperModel(
                str(model_dir),
                device=desired_device,
                compute_type=desired_compute,
                cpu_threads=profile.cpu_threads,
                local_files_only=True,
            )
            elapsed = time.perf_counter() - t0
            logger.info(
                "Loaded Whisper '%s' on %s (%s, threads=%d) in %.2fs.",
                model_key,
                desired_device,
                desired_compute,
                profile.cpu_threads,
                elapsed,
            )
            with self._lock:
                self._model = model
                self._loaded_key = model_key
                self._loaded_device = desired_device
                self._loaded_compute_type = desired_compute
                self._last_used = time.monotonic()
            return
        except MemoryError as exc:
            raise InsufficientMemoryError(f"Insufficient memory while loading '{model_key}': {exc}") from exc
        except Exception as exc:
            if desired_device == "cuda":
                logger.warning("CUDA load failed (%s); falling back to CPU int8.", exc)
                warning = f"CUDA init failed ({exc}); running on CPU int8 fallback."
                try:
                    t0 = time.perf_counter()
                    model = WhisperModel(
                        str(model_dir),
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=profile.cpu_threads,
                        local_files_only=True,
                    )
                    logger.info("Loaded Whisper '%s' on CPU int8 fallback in %.2fs.", model_key, time.perf_counter() - t0)
                    with self._lock:
                        self._model = model
                        self._loaded_key = model_key
                        self._loaded_device = "cpu"
                        self._loaded_compute_type = "int8"
                        self._fallback_warning = warning
                        self._last_used = time.monotonic()
                    return
                except Exception as cpu_exc:
                    raise CudaInitError(
                        f"CUDA failed ({exc}) and CPU fallback also failed ({cpu_exc})."
                    ) from cpu_exc
            raise TranscriptionError(f"Failed to load speech model '{model_key}': {exc}") from exc

    def transcribe(
        self,
        audio_16k: np.ndarray,
        model_key: str,
        profile: RuntimeProfile,
        language_code: str = "en-IN",
        context_mode: str = "general",
        vocab_terms: list[str] | None = None,
        user_hint: str = "",
        use_internal_vad: bool = True,
    ) -> TranscriptionResult:
        """Transcribe a 16 kHz mono float32 audio array offline."""
        if audio_16k.size < 1600:  # < 100 ms
            return TranscriptionResult(
                text="",
                detected_language=language_code or "unknown",
                language_probability=0.0,
                duration_audio_s=audio_16k.size / 16000.0,
                inference_time_s=0.0,
                device_used=profile.device,
                compute_type_used=profile.compute_type,
                model_key=model_key,
            )

        self._load_model(model_key, profile)

        whisper_lang = resolve_whisper_language(language_code)
        initial_prompt = build_initial_prompt(
            language_code=language_code,
            context_mode=context_mode,
            vocab_terms=vocab_terms,
            user_hint=user_hint,
        )

        # Normalize peak slightly if speech is very quiet (without clipping)
        samples = audio_16k.astype(np.float32, copy=False).reshape(-1)
        peak = float(np.max(np.abs(samples)))
        if 0.005 < peak < 0.25:
            gain = min(4.0, 0.5 / peak)
            samples = np.clip(samples * gain, -1.0, 1.0)

        t0 = time.perf_counter()
        try:
            with self._lock:
                model = self._model
                device_used = self._loaded_device
                compute_used = self._loaded_compute_type
                warning = self._fallback_warning
            if model is None:
                raise TranscriptionError("Speech model was unexpectedly unloaded.")

            # Check for missing/corrupt internal VAD OR missing CUDA DLLs
            vad_params = {"min_silence_duration_ms": 500, "speech_pad_ms": 300} if use_internal_vad else None
            segments, info = model.transcribe(
                samples,
                language=whisper_lang,
                task="transcribe",
                beam_size=profile.beam_size,
                best_of=max(1, min(3, profile.beam_size)),
                temperature=0.0,
                condition_on_previous_text=False,
                compression_ratio_threshold=2.2,
                log_prob_threshold=-1.0,
                no_speech_threshold=0.6,
                repetition_penalty=1.08,
                initial_prompt=initial_prompt or None,
                vad_filter=use_internal_vad,
                vad_parameters=vad_params,
            )
            text_parts = []
            for seg in segments:
                seg_text = seg.text.strip()
                if seg_text:
                    # Drop high no-speech probability hallucinations
                    if getattr(seg, "no_speech_prob", 0.0) > 0.85 and len(seg_text.split()) <= 4:
                        continue
                    text_parts.append(seg_text)
            raw_text = " ".join(text_parts).strip()
        except TranscriptionError:
            raise
        except Exception as exc:
            err_msg = str(exc)
            low_err = err_msg.lower()
            # Graceful recovery if faster-whisper's bundled silero_vad_v6.onnx is unavailable/corrupt
            if use_internal_vad and (
                "onnxruntimeerror" in low_err
                or "silero_vad" in low_err
                or "no_suchfile" in low_err
            ):
                logger.warning(
                    "Internal Whisper VAD failed (%s); retrying transcription without internal VAD.",
                    err_msg,
                )
                return self.transcribe(
                    audio_16k=audio_16k,
                    model_key=model_key,
                    profile=profile,
                    language_code=language_code,
                    context_mode=context_mode,
                    vocab_terms=vocab_terms,
                    user_hint=user_hint,
                    use_internal_vad=False,
                )
            if "cuda" in low_err or "cublas" in low_err or "cudnn" in low_err:
                logger.warning("Runtime CUDA failure (%s); retrying once on CPU int8.", err_msg)
                self.unload()
                cpu_profile = RuntimeProfile(
                    mode=profile.mode,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=profile.cpu_threads,
                    beam_size=min(2, profile.beam_size),
                    idle_unload_seconds=profile.idle_unload_seconds,
                    animations_enabled=profile.animations_enabled,
                    dashboard_poll_ms=profile.dashboard_poll_ms,
                    description="CPU int8 runtime fallback",
                )
                result = self.transcribe(
                    audio_16k=audio_16k,
                    model_key=model_key,
                    profile=cpu_profile,
                    language_code=language_code,
                    context_mode=context_mode,
                    vocab_terms=vocab_terms,
                    user_hint=user_hint,
                    use_internal_vad=use_internal_vad,
                )
                result.fallback_warning = f"Runtime CUDA error ({err_msg}); completed on CPU fallback."
                return result
            raise TranscriptionError(f"Transcription failed: {err_msg}") from exc

        elapsed = time.perf_counter() - t0
        audio_dur = samples.size / 16000.0

        # Suppress classic Whisper silence hallucination on very short quiet clips
        if audio_dur < 1.8 and raw_text.lower() in _SILENCE_HALLUCINATIONS:
            rms = float(np.sqrt(np.mean(np.square(audio_16k, dtype=np.float32))))
            if rms < 0.02:
                raw_text = ""

        with self._lock:
            self._last_used = time.monotonic()
        self._schedule_idle_unload(profile.idle_unload_seconds)

        logger.info(
            "Transcribed %.2fs audio in %.2fs on %s (%s) -> %d words.",
            audio_dur,
            elapsed,
            device_used,
            compute_used,
            len(raw_text.split()),
        )
        return TranscriptionResult(
            text=raw_text,
            detected_language=str(getattr(info, "language", language_code or "unknown")),
            language_probability=float(getattr(info, "language_probability", 0.0) or 0.0),
            duration_audio_s=audio_dur,
            inference_time_s=elapsed,
            device_used=device_used,
            compute_type_used=compute_used,
            model_key=model_key,
            fallback_warning=warning,
        )

