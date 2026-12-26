"""Tests for audio resampling, energy VAD, hardware detection, and performance profiles."""

import numpy as np

from voxflow.audio.recorder import resample_linear
from voxflow.audio.vad import VoiceActivityDetector
from voxflow.core.constants import PERF_BALANCED, PERF_BATTERY_SAVER, PERF_PERFORMANCE
from voxflow.core.hardware_detection import HardwareInfo, detect_hardware
from voxflow.core.performance import resolve_runtime_profile
from voxflow.speech.language_manager import build_initial_prompt, resolve_whisper_language


def test_resample_linear_shape_and_dtype():
    src = np.sin(np.linspace(0, 20 * np.pi, 48000, dtype=np.float32))
    out = resample_linear(src, src_rate=48000, dst_rate=16000)
    assert out.dtype == np.float32
    assert abs(out.size - 16000) <= 2


def test_energy_vad_detects_silence_vs_speech():
    vad = VoiceActivityDetector(backend="energy", threshold=0.35)
    silence = np.zeros(4096, dtype=np.float32)
    t = np.linspace(0, 0.256, 4096, dtype=np.float32)
    tone = 0.25 * np.sin(2 * np.pi * 300 * t).astype(np.float32)

    assert vad.speech_probability(silence) < 0.2
    assert vad.speech_probability(tone) > 0.5


def test_energy_vad_trim_preserves_padding():
    vad = VoiceActivityDetector(backend="energy", threshold=0.3)
    sil = np.zeros(16000, dtype=np.float32)
    t = np.linspace(0, 0.5, 8000, dtype=np.float32)
    speech = 0.25 * np.sin(2 * np.pi * 250 * t).astype(np.float32)
    clip = np.concatenate([sil, speech, sil])
    trimmed = vad.trim_silence(clip, sample_rate=16000, pad_ms=350)
    assert trimmed.size > speech.size
    assert trimmed.size < clip.size


def test_hardware_detection_and_profiles():
    hw = detect_hardware(force_refresh=True)
    assert hw.cpu_cores_logical >= 1
    assert hw.ram_total_mb >= 512

    fake_rtx = HardwareInfo(
        cpu_name="Intel Core i5",
        cpu_cores_physical=6,
        cpu_cores_logical=12,
        ram_total_mb=16384,
        ram_available_mb=9000,
        gpu_name="NVIDIA GeForce RTX 3050 Laptop GPU",
        gpu_vram_mb=4096,
        gpu_driver="610.91",
        cuda_available=True,
        cuda_device_count=1,
        cuda_note="ok",
        on_battery=True,
        battery_percent=65,
        os_version="Windows 11",
        python_version="3.13.2",
    )

    bs = resolve_runtime_profile(PERF_BATTERY_SAVER, hw=fake_rtx)
    assert bs.device == "cpu"
    assert bs.compute_type == "int8"
    assert bs.animations_enabled is False

    bal_batt = resolve_runtime_profile(PERF_BALANCED, hw=fake_rtx)
    assert bal_batt.device == "cpu"  # saves battery when unplugged!

    fake_rtx.on_battery = False
    bal_ac = resolve_runtime_profile(PERF_BALANCED, hw=fake_rtx)
    assert bal_ac.device == "cuda"
    assert bal_ac.compute_type == "int8_float16"

    perf = resolve_runtime_profile(PERF_PERFORMANCE, hw=fake_rtx)
    assert perf.device == "cuda"
    assert perf.beam_size == 5


def test_language_manager_indian_english():
    assert resolve_whisper_language("auto") is None
    assert resolve_whisper_language("en-IN") == "en"
    assert resolve_whisper_language("hi") == "hi"
    # Clean default avoids Whisper prompt hallucination loops
    assert build_initial_prompt("en-IN") == ""
    assert "React.js" in build_initial_prompt("en-IN", vocab_terms=["React.js", "VoxFlow"])
    assert build_initial_prompt("en-IN", user_hint="Custom spelling.") == "Custom spelling."


def test_default_mic_handles_sounddevice_input_output_pair():
    """Regression test: sounddevice.default.device is _InputOutputPair, not list/tuple."""
    from voxflow.audio.microphone_manager import list_microphones
    from voxflow.audio.recorder import AudioRecorder

    mics = list_microphones()
    if mics:
        assert any(m.is_default for m in mics), "Default microphone must be detected accurately"
    rec = AudioRecorder()
    try:
        rec.start(preferred_device="", vad_enabled=False, auto_stop_on_silence=False)
        assert rec.is_recording
    finally:
        rec.cancel()

