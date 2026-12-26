"""Tests for ModelManager status, compatibility checks, and delete behavior."""

from pathlib import Path

from voxflow.core.constants import DEFAULT_MODEL_KEY, MODEL_CATALOG
from voxflow.speech.model_manager import ModelManager


def test_model_manager_statuses_and_missing_check(tmp_path: Path):
    mm = ModelManager(configured_dir=str(tmp_path))
    assert mm.storage_dir == tmp_path
    assert not mm.is_installed(DEFAULT_MODEL_KEY)

    statuses = mm.list_statuses(include_advanced=True)
    keys = {s.spec.key for s in statuses}
    assert {"tiny", "base", "small", "medium"}.issubset(keys)
    assert len(statuses) == len(MODEL_CATALOG)

    # Simulate a valid local model directory (model.bin > 1 MB + config.json)
    base_dir = mm.get_model_path("base")
    base_dir.mkdir(parents=True)
    (base_dir / "config.json").write_text("{}", encoding="utf-8")
    (base_dir / "model.bin").write_bytes(b"\x00" * (1_100_000))
    assert mm.is_installed("base")
    assert mm.get_installed_size_bytes("base") >= 1_100_000

    freed = mm.delete_model("base")
    assert freed >= 1_100_000
    assert not mm.is_installed("base")


def test_whisper_engine_retries_without_internal_vad_on_onnx_missing(monkeypatch, tmp_path: Path):
    import numpy as np
    from voxflow.core.performance import RuntimeProfile
    from voxflow.speech.whisper_engine import WhisperEngine

    mm = ModelManager(configured_dir=str(tmp_path))
    eng = WhisperEngine(mm)
    calls = []

    class _FakeSeg:
        text = "Hello VoxFlow."
        no_speech_prob = 0.0

    class _FakeInfo:
        language = "en"
        language_probability = 0.99

    class _FakeModel:
        def transcribe(self, samples, **kwargs):
            calls.append(kwargs.get("vad_filter"))
            if kwargs.get("vad_filter"):
                raise RuntimeError("[ONNXRuntimeError] : 3 : NO_SUCHFILE : silero_vad_v6.onnx")
            return ([_FakeSeg()], _FakeInfo())

    monkeypatch.setattr(eng, "_load_model", lambda key, prof: None)
    eng._model = _FakeModel()
    eng._loaded_key = "base"
    eng._loaded_device = "cpu"
    eng._loaded_compute_type = "int8"

    prof = RuntimeProfile("balanced", "cpu", "int8", 4, 2, 0, True, 2000, "test")
    audio = np.full(16000, 0.05, dtype=np.float32)
    res = eng.transcribe(audio, "base", prof, use_internal_vad=True)
    assert calls == [True, False]
    assert res.text == "Hello VoxFlow."

