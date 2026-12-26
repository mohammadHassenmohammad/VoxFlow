"""Voice Activity Detection: lightweight Silero VAD ONNX + adaptive RMS energy fallback.

Runs Silero VAD using onnxruntime (already installed with faster-whisper) so we
never pull PyTorch (>2 GB) into VoxFlow.
"""

from __future__ import annotations

import logging
import urllib.request
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from voxflow.core.constants import SILERO_VAD_FILENAME, SILERO_VAD_ONNX_URL
from voxflow.core.paths import get_vad_dir

logger = logging.getLogger("voxflow.vad")


def get_silero_model_path() -> Path:
    return get_vad_dir() / SILERO_VAD_FILENAME


def is_silero_installed() -> bool:
    path = get_silero_model_path()
    return path.exists() and path.stat().st_size > 100_000


def download_silero_model(progress_cb: Optional[Callable[[int, int], None]] = None) -> Path:
    """Download the compact (~2.2 MB) Silero VAD ONNX model."""
    dest = get_silero_model_path()
    tmp = dest.with_suffix(".onnx.part")
    req = urllib.request.Request(SILERO_VAD_ONNX_URL, headers={"User-Agent": "VoxFlow/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with tmp.open("wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, total)
    tmp.replace(dest)
    logger.info("Downloaded Silero VAD ONNX model (%d bytes).", dest.stat().st_size)
    return dest


class VoiceActivityDetector:
    """Detects speech activity on 16 kHz mono float32 audio chunks."""

    def __init__(self, backend: str = "auto", threshold: float = 0.45) -> None:
        self.backend = backend  # "auto" | "silero" | "energy"
        self.threshold = float(threshold)
        self._session = None
        self._state: Optional[np.ndarray] = None
        self._context: Optional[np.ndarray] = None
        self._using_silero = False
        self._noise_floor = 0.008
        self._init_backend()

    @property
    def active_backend(self) -> str:
        return "silero" if self._using_silero else "energy"

    def _init_backend(self) -> None:
        if self.backend == "energy":
            self._using_silero = False
            return
        model_path = get_silero_model_path()
        if not model_path.exists():
            self._using_silero = False
            return
        try:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.log_severity_level = 3
            self._session = ort.InferenceSession(
                str(model_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self.reset()
            self._using_silero = True
            logger.info("Silero VAD ONNX initialized (CPU single-thread).")
        except Exception as exc:
            logger.warning("Silero VAD ONNX init failed; falling back to energy VAD: %s", exc)
            self._session = None
            self._using_silero = False

    def reset(self) -> None:
        """Reset streaming VAD hidden state before each recording session."""
        if self._session is not None:
            self._state = np.zeros((2, 1, 128), dtype=np.float32)
            self._context = np.zeros((1, 64), dtype=np.float32)
        self._noise_floor = 0.008

    def speech_probability(self, audio_16k: np.ndarray) -> float:
        """Return speech probability in [0.0, 1.0] for a 16 kHz mono float32 chunk."""
        if audio_16k.size == 0:
            return 0.0
        if self._using_silero and self._session is not None:
            try:
                return self._silero_prob(audio_16k)
            except Exception as exc:
                logger.debug("Silero inference error, using energy fallback: %s", exc)
                self._using_silero = False
        return self._energy_prob(audio_16k)

    def _silero_prob(self, audio_16k: np.ndarray) -> float:
        """Evaluate Silero VAD v5 ONNX in 512-sample (32 ms) windows."""
        window = 512
        flat = audio_16k.astype(np.float32, copy=False).reshape(-1)
        if flat.size < window:
            return self._energy_prob(flat)
        probs = []
        sr_arr = np.array(16000, dtype=np.int64)
        for start in range(0, flat.size - window + 1, window):
            chunk = flat[start : start + window].reshape(1, window)
            if self._context is None:
                self._context = np.zeros((1, 64), dtype=np.float32)
            if self._state is None:
                self._state = np.zeros((2, 1, 128), dtype=np.float32)
            inp = np.concatenate([self._context, chunk], axis=1)
            ort_inputs = {
                "input": inp,
                "state": self._state,
                "sr": sr_arr,
            }
            out, new_state = self._session.run(None, ort_inputs)
            self._state = new_state
            self._context = chunk[:, -64:]
            probs.append(float(out.squeeze()))
        return max(probs) if probs else 0.0

    def _energy_prob(self, audio_16k: np.ndarray) -> float:
        """Adaptive RMS energy fallback with fast noise-floor tracking."""
        rms = float(np.sqrt(np.mean(np.square(audio_16k, dtype=np.float32))))
        if rms < self._noise_floor * 1.6:
            self._noise_floor = 0.92 * self._noise_floor + 0.08 * max(rms, 0.002)
        ratio = rms / max(self._noise_floor, 0.003)
        # Map ratio smoothly into [0, 1]
        if rms < 0.006:
            return 0.05
        return float(np.clip((ratio - 1.3) / 4.0, 0.0, 1.0))

    def is_speech(self, audio_16k: np.ndarray) -> bool:
        return self.speech_probability(audio_16k) >= self.threshold

    def trim_silence(
        self,
        audio_16k: np.ndarray,
        sample_rate: int = 16000,
        pad_ms: int = 350,
    ) -> np.ndarray:
        """Trim leading/trailing silence conservatively so quiet laptop mics are never wiped."""
        if audio_16k.size < sample_rate // 10:
            return audio_16k
        self.reset()
        frame = int(sample_rate * 0.064)  # 64 ms
        pad_samples = int(sample_rate * (pad_ms / 1000.0))
        flat = audio_16k.reshape(-1)
        rms_all = float(np.sqrt(np.mean(np.square(flat, dtype=np.float32))))
        # Only drop truly dead digital silence (many laptop mics record normal speech at 0.002–0.015 RMS)
        if rms_all < 0.0005:
            return np.zeros(0, dtype=np.float32)

        first_speech: Optional[int] = None
        last_speech: Optional[int] = None
        for idx in range(0, flat.size, frame):
            chunk = flat[idx : idx + frame]
            if chunk.size < 256:
                break
            if self.is_speech(chunk):
                if first_speech is None:
                    first_speech = idx
                last_speech = idx + chunk.size

        if first_speech is None or last_speech is None:
            # Conservative fallback: never discard an explicit dictation capture on a quiet mic
            return flat.copy()

        start = max(0, first_speech - pad_samples)
        end = min(flat.size, last_speech + pad_samples)
        return flat[start:end].copy()

