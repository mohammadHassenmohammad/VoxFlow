"""Application constants, model catalog, languages, and defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

APP_NAME = "VoxFlow"
APP_TITLE = "VoxFlow – AI Voice Typing"
APP_ID = "VoxFlow.AIVoiceTyping.1.0"
APP_VERSION = "1.0.0"
ORG_NAME = "VoxFlow"


@dataclass(frozen=True)
class ModelSpec:
    """Metadata for a supported Faster-Whisper model."""

    key: str
    display_name: str
    repo_id: str
    size_mb: int
    ram_mb: int
    vram_mb: int
    relative_speed: str
    accuracy_label: str
    multilingual: bool
    recommended_for: str
    description: str
    advanced: bool = False


MODEL_CATALOG: Dict[str, ModelSpec] = {
    "tiny": ModelSpec(
        key="tiny",
        display_name="Tiny",
        repo_id="Systran/faster-whisper-tiny",
        size_mb=75,
        ram_mb=350,
        vram_mb=500,
        relative_speed="Fastest (~10×)",
        accuracy_label="Basic",
        multilingual=True,
        recommended_for="Battery Saver / older CPUs",
        description="Ultra-lightweight multilingual model. Best for very low-power laptops and quick notes.",
    ),
    "base": ModelSpec(
        key="base",
        display_name="Base (Default)",
        repo_id="Systran/faster-whisper-base",
        size_mb=145,
        ram_mb=500,
        vram_mb=700,
        relative_speed="Very Fast (~7×)",
        accuracy_label="Good",
        multilingual=True,
        recommended_for="Most laptops (CPU or GPU)",
        description="Recommended default. Compact download with strong accuracy and low battery usage.",
    ),
    "small": ModelSpec(
        key="small",
        display_name="Small",
        repo_id="Systran/faster-whisper-small",
        size_mb=465,
        ram_mb=1000,
        vram_mb=1200,
        relative_speed="Fast (~4×)",
        accuracy_label="Very Good",
        multilingual=True,
        recommended_for="Indian English, technical terms, RTX 3050",
        description="Noticeably better accuracy for accents, punctuation, and programming vocabulary.",
    ),
    "medium": ModelSpec(
        key="medium",
        display_name="Medium",
        repo_id="Systran/faster-whisper-medium",
        size_mb=1460,
        ram_mb=2400,
        vram_mb=2600,
        relative_speed="Moderate (~2×)",
        accuracy_label="Excellent",
        multilingual=True,
        recommended_for="RTX 3050 (4 GB VRAM) / desktop CPUs",
        description="High-accuracy multilingual model. Runs smoothly on 4 GB GPUs with int8_float16.",
    ),
    "large-v3-turbo": ModelSpec(
        key="large-v3-turbo",
        display_name="Large v3 Turbo",
        repo_id="deepdml/faster-whisper-large-v3-turbo-ct2",
        size_mb=1620,
        ram_mb=3200,
        vram_mb=3000,
        relative_speed="Fast on GPU (~3×)",
        accuracy_label="Near Best",
        multilingual=True,
        recommended_for="Advanced / NVIDIA GPU",
        description="Pruned Large-v3 decoder offering near-flagship accuracy at much higher speed.",
        advanced=True,
    ),
    "distil-small.en": ModelSpec(
        key="distil-small.en",
        display_name="Distil Small (EN)",
        repo_id="Systran/faster-distil-whisper-small.en",
        size_mb=335,
        ram_mb=850,
        vram_mb=1000,
        relative_speed="Very Fast (~6×)",
        accuracy_label="High (English)",
        multilingual=False,
        recommended_for="Advanced / English-only dictation",
        description="Distilled English-only model optimized for speed and low memory usage.",
        advanced=True,
    ),
}

DEFAULT_MODEL_KEY = "base"

# Silero VAD ONNX model (~2.2 MB, optional download, zero PyTorch dependency)
SILERO_VAD_ONNX_URL = (
    "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
)
SILERO_VAD_FILENAME = "silero_vad.onnx"

# Languages supported by Whisper
LANGUAGES: List[tuple[str, str]] = [
    ("auto", "Auto-detect"),
    ("en", "English"),
    ("en-IN", "English (India) – Accent & Tech Optimized"),
    ("hi", "Hindi"),
    ("ta", "Tamil"),
    ("te", "Telugu"),
    ("bn", "Bengali"),
    ("mr", "Marathi"),
    ("gu", "Gujarati"),
    ("kn", "Kannada"),
    ("ml", "Malayalam"),
    ("pa", "Punjabi"),
    ("ur", "Urdu"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("pt", "Portuguese"),
    ("it", "Italian"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("zh", "Chinese"),
    ("ar", "Arabic"),
    ("ru", "Russian"),
]

# Recording modes
RECORDING_MODE_HOLD = "hold"
RECORDING_MODE_TOGGLE = "toggle"

# Correction modes
CORRECTION_RAW = "raw"
CORRECTION_SMART = "smart"
CORRECTION_PROFESSIONAL = "professional"

CORRECTION_MODES: List[tuple[str, str, str]] = [
    (CORRECTION_RAW, "Raw Mode", "Preserves original transcription with basic punctuation only."),
    (CORRECTION_SMART, "Smart Mode", "Fixes grammar, spelling, fillers, repeats, and punctuation while preserving meaning."),
    (CORRECTION_PROFESSIONAL, "Professional Mode", "Refines phrasing into polished, clear professional writing without inventing facts."),
]

# Context modes
CONTEXT_GENERAL = "general"
CONTEXT_CASUAL = "casual"
CONTEXT_EMAIL = "email"
CONTEXT_ACADEMIC = "academic"
CONTEXT_TECHNICAL = "technical"

CONTEXT_MODES: List[tuple[str, str, str]] = [
    (CONTEXT_GENERAL, "General Conversation", "Balanced punctuation and natural sentence flow."),
    (CONTEXT_CASUAL, "Casual Messaging", "Concise, natural tone suited for WhatsApp, Discord, and chat."),
    (CONTEXT_EMAIL, "Professional Email", "Structured sentences with polite phrasing and clean paragraphing."),
    (CONTEXT_ACADEMIC, "Academic Writing", "Formal tone, avoids contractions, careful punctuation."),
    (CONTEXT_TECHNICAL, "Technical & Coding", "Protects identifiers, camelCase, CLI flags, URLs, and dev terms."),
]

# Performance modes
PERF_BATTERY_SAVER = "battery_saver"
PERF_BALANCED = "balanced"
PERF_PERFORMANCE = "performance"

PERFORMANCE_MODES: List[tuple[str, str, str]] = [
    (PERF_BATTERY_SAVER, "Battery Saver", "CPU int8 only, zero GPU wake-ups, minimal animations, fast model unload."),
    (PERF_BALANCED, "Balanced", "Auto-selects best hardware config for speed, accuracy, and efficiency."),
    (PERF_PERFORMANCE, "Performance", "Prefers NVIDIA CUDA acceleration, larger beam size, keeps model warm."),
]

# Insertion strategies
INSERT_CLIPBOARD = "clipboard"
INSERT_SENDINPUT = "sendinput"
INSERT_COPY_ONLY = "copy_only"

# Shortcut actions
ACTION_START = "start_recording"
ACTION_STOP = "stop_recording"
ACTION_CANCEL = "cancel_recording"
ACTION_TOGGLE = "toggle_recording"
ACTION_REPROCESS = "reprocess_previous"
ACTION_OPEN_APP = "open_app"
ACTION_OPEN_SETTINGS = "open_settings"

DEFAULT_SHORTCUTS: Dict[str, str] = {
    ACTION_START: "Ctrl+Alt+Space",
    ACTION_STOP: "",
    ACTION_CANCEL: "Escape",
    ACTION_TOGGLE: "Ctrl+Shift+Space",
    ACTION_REPROCESS: "Ctrl+Alt+R",
    ACTION_OPEN_APP: "Ctrl+Alt+O",
    ACTION_OPEN_SETTINGS: "Ctrl+Alt+,",
}

SHORTCUT_ACTION_LABELS: Dict[str, str] = {
    ACTION_START: "Push-to-Talk / Start Recording",
    ACTION_STOP: "Stop Recording (optional separate key)",
    ACTION_CANCEL: "Cancel Recording (active only while recording)",
    ACTION_TOGGLE: "Toggle Recording (Start / Stop)",
    ACTION_REPROCESS: "Reprocess Previous Transcription",
    ACTION_OPEN_APP: "Open VoxFlow Window",
    ACTION_OPEN_SETTINGS: "Open Settings",
}

DEFAULT_SETTINGS: Dict[str, object] = {
    # General
    "start_with_windows": False,
    "minimize_to_tray": True,
    "start_minimized": False,
    "show_notifications": True,
    "overlay_enabled": True,
    "overlay_always_on_top": True,
    "overlay_position": "bottom_center",  # top_left, top_center, top_right, bottom_left, bottom_center, bottom_right, custom
    "overlay_custom_x": -1,
    "overlay_custom_y": -1,
    "overlay_live_preview": False,
    "preview_before_insert": False,
    # Voice / Audio
    "microphone_device": "",  # empty = system default
    "recording_mode": RECORDING_MODE_HOLD,
    "language": "en",
    "vad_enabled": True,
    "vad_backend": "auto",  # auto, silero, energy
    "silence_timeout_ms": 1800,
    "auto_stop_on_silence": False,
    "pre_roll_ms": 200,
    "post_roll_ms": 260,
    "max_recording_seconds": 180,
    "play_sound_cues": True,
    # Speech Model
    "selected_model": DEFAULT_MODEL_KEY,
    "model_storage_dir": "",  # empty = default %LOCALAPPDATA%\VoxFlow\models
    "beam_size_override": 0,  # 0 = use performance mode default
    "initial_prompt_hint": "",
    "model_idle_unload_seconds": -1,  # -1 = use performance mode default
    # Correction
    "correction_mode": CORRECTION_RAW,
    "context_mode": CONTEXT_GENERAL,
    "remove_fillers": False,
    "remove_repeats": False,
    "spoken_punctuation": False,
    "smart_capitalization": False,
    "apply_vocabulary": False,
    "expression_aware_formatting": False,
    # Optional Local LLM (disabled by default)
    "local_llm_enabled": False,
    "local_llm_endpoint": "http://127.0.0.1:11434/api/generate",
    "local_llm_model": "llama3.2:1b",
    "local_llm_timeout_s": 12,
    # Insertion
    "insertion_strategy": INSERT_CLIPBOARD,
    "restore_clipboard": True,
    "clipboard_restore_delay_ms": 160,
    "insert_trailing_space": False,
    "verify_target_window": True,
    # Performance
    "performance_mode": PERF_BALANCED,
    # Privacy
    "history_enabled": True,
    "log_dictated_text": False,
    "auto_clear_history_days": 0,  # 0 = never
    # Shortcuts
    "shortcuts": dict(DEFAULT_SHORTCUTS),
}

