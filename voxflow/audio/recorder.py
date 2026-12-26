"""On-demand microphone recorder with resampling, waveform levels, and buffer cleanup.

Guarantees:
  - Microphone is ONLY opened when the user explicitly starts dictation.
  - Zero background recording while idle.
  - Generous post-roll capture so the final word is never truncated.
  - Immediate release of temporary audio buffers after stop/cancel.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, List, Optional

import numpy as np

from voxflow.audio.microphone_manager import list_microphones, resolve_device_index
from voxflow.audio.vad import VoiceActivityDetector
from voxflow.core.errors import MicrophoneError

logger = logging.getLogger("voxflow.recorder")

TARGET_SAMPLE_RATE = 16000


def resample_linear(audio: np.ndarray, src_rate: int, dst_rate: int = TARGET_SAMPLE_RATE) -> np.ndarray:
    """Fast, dependency-free linear resampler to 16 kHz mono float32."""
    if src_rate == dst_rate or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    ratio = dst_rate / float(src_rate)
    out_len = max(1, int(round(audio.size * ratio)))
    x_old = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


class AudioRecorder:
    """Captures 16 kHz mono float32 audio strictly between start() and stop()."""

    def __init__(
        self,
        on_level: Optional[Callable[[float, float], None]] = None,
        on_auto_stop: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[MicrophoneError], None]] = None,
    ) -> None:
        self._on_level = on_level  # (rms_level_0_1, elapsed_seconds)
        self._on_auto_stop = on_auto_stop  # reason: "silence" | "max_duration"
        self._on_error = on_error

        self._lock = threading.RLock()
        self._stream = None
        self._recording = False
        self._cancelled = False
        self._chunks: List[np.ndarray] = []
        self._capture_rate = TARGET_SAMPLE_RATE
        self._start_time = 0.0
        self._last_speech_time = 0.0
        self._speech_detected = False
        self._auto_stop_fired = False

        # Configurable per session
        self._vad: Optional[VoiceActivityDetector] = None
        self._vad_enabled = True
        self._auto_stop_on_silence = False
        self._silence_timeout_s = 1.8
        self._max_duration_s = 180.0
        self._post_roll_s = 0.35

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def elapsed_seconds(self) -> float:
        with self._lock:
            if not self._recording:
                return 0.0
            return max(0.0, time.monotonic() - self._start_time)

    def start(
        self,
        preferred_device: str = "",
        vad_enabled: bool = True,
        vad_backend: str = "auto",
        auto_stop_on_silence: bool = False,
        silence_timeout_ms: int = 1800,
        max_recording_seconds: int = 180,
        post_roll_ms: int = 350,
    ) -> None:
        """Open the microphone and begin capturing audio."""
        import sounddevice as sd

        with self._lock:
            if self._recording:
                return
            self._chunks.clear()
            self._cancelled = False
            self._auto_stop_fired = False
            self._speech_detected = False
            self._vad_enabled = vad_enabled
            self._auto_stop_on_silence = auto_stop_on_silence
            self._silence_timeout_s = max(0.6, silence_timeout_ms / 1000.0)
            self._max_duration_s = max(5.0, float(max_recording_seconds))
            self._post_roll_s = max(0.0, min(1.0, post_roll_ms / 1000.0))
            if vad_enabled and auto_stop_on_silence:
                # Only load ONNX VAD upfront when live silence auto-stop actually needs it!
                # Otherwise Faster-Whisper's bundled silero_vad_v6.onnx handles VAD in one fast pass.
                self._vad = VoiceActivityDetector(backend=vad_backend)
                self._vad.reset()
            else:
                self._vad = None

        # Fast path: when using system default mic, skip the slow 350+ ms full device scan!
        if not preferred_device:
            device_idx = None
        else:
            mics = list_microphones()
            if not mics:
                raise MicrophoneError(
                    "No microphone detected.",
                    "Connect a microphone or headset and verify it is enabled in Windows Sound Settings.",
                )
            device_idx = resolve_device_index(preferred_device)
            if device_idx is None:
                raise MicrophoneError(
                    f"Microphone '{preferred_device}' is unavailable.",
                    "Check your microphone connection or choose another input device in Voice Settings.",
                )

        try:
            if device_idx is None:
                try:
                    dev_info = sd.query_devices(kind="input")
                    query_id = dev_info.get("index", "default")
                except Exception as exc:
                    raise MicrophoneError(
                        "No default microphone detected.",
                        "Connect a microphone or headset and verify it is enabled in Windows Sound Settings.",
                    ) from exc
            else:
                query_id = int(device_idx)
                dev_info = sd.query_devices(query_id)
            native_rate = int(dev_info.get("default_samplerate", TARGET_SAMPLE_RATE))
            preferred_rates = [TARGET_SAMPLE_RATE, native_rate, 48000, 44100]
            # Deduplicate preserving order
            rates: List[int] = []
            for r in preferred_rates:
                if r > 0 and r not in rates:
                    rates.append(r)

            stream = None
            last_exc: Optional[Exception] = None
            for rate in rates:
                blocksize = max(512, int(rate * 0.032))  # ~32 ms blocks
                try:
                    stream = sd.InputStream(
                        device=device_idx,
                        samplerate=rate,
                        channels=1,
                        dtype="float32",
                        blocksize=blocksize,
                        callback=self._audio_callback,
                    )
                    stream.start()
                    self._capture_rate = rate
                    break
                except Exception as exc:
                    last_exc = exc
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:
                            pass
                        stream = None

            if stream is None:
                msg = str(last_exc or "Unable to open audio stream.")
                low = msg.lower()
                if "access" in low or "permission" in low or "denied" in low:
                    raise MicrophoneError(
                        "Microphone permission was denied by Windows.",
                        "Open Windows Settings → Privacy & Security → Microphone and allow desktop apps.",
                    )
                raise MicrophoneError(f"Could not open microphone: {msg}")

            now = time.monotonic()
            with self._lock:
                self._stream = stream
                self._recording = True
                self._start_time = now
                self._last_speech_time = now
            logger.info("Recording started (device=%s, rate=%d Hz, vad=%s).", query_id, self._capture_rate, self._vad.active_backend if self._vad else "whisper-inline")
        except MicrophoneError:
            raise
        except Exception as exc:
            raise MicrophoneError(f"Microphone initialization failed: {exc}") from exc

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            # Handle sudden disconnection / overflow gently
            if getattr(status, "input_overflow", False):
                logger.debug("Audio input overflow.")
            else:
                logger.debug("Audio stream status: %s", status)

        with self._lock:
            if not self._recording or self._cancelled:
                return
            mono = indata[:, 0].copy() if indata.ndim > 1 else indata.copy().reshape(-1)
            self._chunks.append(mono)
            now = time.monotonic()
            elapsed = now - self._start_time
            capture_rate = self._capture_rate
            vad = self._vad
            auto_silence = self._auto_stop_on_silence
            silence_timeout = self._silence_timeout_s
            max_dur = self._max_duration_s

        # Calculate RMS level for smooth overlay waveform (scaled perceptually)
        rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float32)))) if mono.size else 0.0
        level = min(1.0, (rms / 0.12) ** 0.75) if rms > 0.001 else 0.0

        if self._on_level:
            try:
                self._on_level(level, elapsed)
            except Exception:
                pass

        # Silence auto-stop & max duration check
        should_stop_reason: Optional[str] = None
        if elapsed >= max_dur:
            should_stop_reason = "max_duration"
        elif auto_silence and vad is not None:
            chunk_16k = resample_linear(mono, capture_rate, TARGET_SAMPLE_RATE)
            if vad.is_speech(chunk_16k):
                with self._lock:
                    self._speech_detected = True
                    self._last_speech_time = now
            else:
                with self._lock:
                    if self._speech_detected and (now - self._last_speech_time) >= silence_timeout:
                        should_stop_reason = "silence"

        if should_stop_reason:
            with self._lock:
                if not self._auto_stop_fired:
                    self._auto_stop_fired = True
                    if self._on_auto_stop:
                        threading.Thread(
                            target=self._on_auto_stop,
                            args=(should_stop_reason,),
                            daemon=True,
                        ).start()

    def stop(self, apply_post_roll: bool = True, trim_silence: bool = True) -> tuple[np.ndarray, int]:
        """Stop recording, close the microphone immediately, and return (audio_16k, duration_ms)."""
        with self._lock:
            if not self._recording:
                return (np.zeros(0, dtype=np.float32), 0)

        # Wait briefly so the final syllable isn't cut off when the user releases the key
        if apply_post_roll and self._post_roll_s > 0:
            time.sleep(self._post_roll_s)

        with self._lock:
            stream = self._stream
            self._stream = None
            self._recording = False
            chunks = self._chunks
            self._chunks = []
            capture_rate = self._capture_rate
            duration_ms = int(max(0.0, (time.monotonic() - self._start_time) * 1000.0))
            vad = self._vad
            self._vad = None

        self._close_stream(stream)

        if not chunks:
            return (np.zeros(0, dtype=np.float32), duration_ms)

        try:
            audio = np.concatenate(chunks, axis=0).astype(np.float32, copy=False)
            chunks.clear()
        except MemoryError:
            chunks.clear()
            raise MicrophoneError("Not enough memory to process recorded audio.")

        # Resample to 16 kHz for Faster-Whisper
        if capture_rate != TARGET_SAMPLE_RATE:
            audio = resample_linear(audio, capture_rate, TARGET_SAMPLE_RATE)

        # Optional gentle silence trim with generous word padding
        if trim_silence and vad is not None and audio.size > TARGET_SAMPLE_RATE // 4:
            trimmed = vad.trim_silence(audio, sample_rate=TARGET_SAMPLE_RATE, pad_ms=350)
            audio = trimmed

        logger.info("Recording stopped (duration=%d ms, samples=%d).", duration_ms, audio.size)
        return (audio, duration_ms)

    def cancel(self) -> None:
        """Abort recording immediately and discard all buffered audio."""
        with self._lock:
            self._cancelled = True
            stream = self._stream
            self._stream = None
            self._recording = False
            self._chunks.clear()
            self._vad = None
        self._close_stream(stream)
        logger.info("Recording cancelled and audio buffer discarded.")

    @staticmethod
    def _close_stream(stream) -> None:
        if stream is None:
            return
        try:
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

