"""Centralized file system paths for VoxFlow."""

from __future__ import annotations

import json
import os
from pathlib import Path

from voxflow.core.constants import APP_NAME


def get_app_data_dir() -> Path:
    """Return the per-user VoxFlow application data directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / APP_NAME
    else:
        base = Path.home() / f".{APP_NAME.lower()}"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_db_path() -> Path:
    """Return the SQLite database file path."""
    return get_app_data_dir() / "voxflow.db"


def get_logs_dir() -> Path:
    """Return the rotating logs directory."""
    path = get_app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_default_models_dir() -> Path:
    """Return the default speech models directory."""
    path = get_app_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_vad_dir() -> Path:
    """Return the directory where the optional Silero VAD ONNX model is stored."""
    path = get_app_data_dir() / "vad"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_bootstrap_config_path() -> Path:
    """Small JSON file storing pre-DB overrides (such as custom DB/model path)."""
    return get_app_data_dir() / "bootstrap.json"


def resolve_models_dir(configured_dir: str = "") -> Path:
    """Resolve the active model storage directory safely."""
    candidate = configured_dir.strip() if configured_dir else ""
    if not candidate:
        bootstrap = get_bootstrap_config_path()
        if bootstrap.exists():
            try:
                data = json.loads(bootstrap.read_text(encoding="utf-8"))
                candidate = str(data.get("model_storage_dir", "")).strip()
            except Exception:
                candidate = ""
    if candidate:
        path = Path(candidate).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        return path
    return get_default_models_dir()


def save_bootstrap_models_dir(model_dir: str) -> None:
    """Persist custom model storage dir in bootstrap.json for fast access."""
    bootstrap = get_bootstrap_config_path()
    data: dict = {}
    if bootstrap.exists():
        try:
            data = json.loads(bootstrap.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data["model_storage_dir"] = model_dir.strip()
    bootstrap.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_directory_size_bytes(path: Path) -> int:
    """Compute real recursive directory size in bytes."""
    if not path.exists():
        return 0
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def format_bytes(size_bytes: int) -> str:
    """Format byte count into a human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024 ** 2):.1f} MB"
    return f"{size_bytes / (1024 ** 3):.2f} GB"

