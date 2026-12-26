"""Microphone device discovery and availability validation via sounddevice."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger("voxflow.microphone")


@dataclass(frozen=True)
class MicrophoneDevice:
    """Represents a selectable Windows audio input device."""

    index: int
    name: str
    host_api: str
    max_input_channels: int
    default_samplerate: float
    is_default: bool


def list_microphones(refresh: bool = False) -> List[MicrophoneDevice]:
    """Query available input devices from PortAudio/sounddevice."""
    try:
        import sounddevice as sd

        if refresh:
            try:
                sd._terminate()
                sd._initialize()
            except Exception as exc:
                logger.debug("sounddevice re-init warning: %s", exc)

        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        default_in = -1
        try:
            default_info = sd.query_devices(kind="input")
            if isinstance(default_info, dict) and "index" in default_info:
                default_in = int(default_info["index"])
        except Exception:
            try:
                default_pair = sd.default.device
                raw_in = default_pair[0]
                if raw_in is not None and int(raw_in) >= 0:
                    default_in = int(raw_in)
            except Exception:
                default_in = -1

        seen_keys: set[tuple[str, str]] = set()
        result: List[MicrophoneDevice] = []
        for idx, dev in enumerate(devices):
            channels = int(dev.get("max_input_channels", 0))
            if channels <= 0:
                continue
            name = str(dev.get("name", f"Input {idx}")).strip()
            api_idx = int(dev.get("hostapi", 0))
            api_name = str(hostapis[api_idx]["name"]) if 0 <= api_idx < len(hostapis) else ""
            # Prefer WASAPI / MME; skip noisy duplicate WDM-KS internal endpoints unless unique
            key = (name.lower(), api_name.lower())
            if key in seen_keys:
                continue
            seen_keys.add(key)
            result.append(
                MicrophoneDevice(
                    index=idx,
                    name=name,
                    host_api=api_name,
                    max_input_channels=channels,
                    default_samplerate=float(dev.get("default_samplerate", 16000.0)),
                    is_default=(idx == default_in),
                )
            )
        # Put default device first, then WASAPI, then MME, then others
        api_rank = {"Windows WASAPI": 0, "MME": 1, "Windows DirectSound": 2}
        result.sort(key=lambda d: (0 if d.is_default else 1, api_rank.get(d.host_api, 3), d.name.lower()))
        return result
    except Exception as exc:
        logger.error("Failed to list microphones: %s", exc)
        return []


def resolve_device_index(preferred_name: str = "") -> Optional[int]:
    """Resolve a saved microphone device name to a live PortAudio index.

    Returns None to use the system default if preferred_name is empty or missing.
    """
    mics = list_microphones()
    if not mics:
        return None
    if not preferred_name:
        for m in mics:
            if m.is_default:
                return m.index
        return mics[0].index
    # Exact match
    for m in mics:
        if f"{m.name} ({m.host_api})" == preferred_name or m.name == preferred_name:
            return m.index
    # Substring match fallback
    low = preferred_name.lower()
    for m in mics:
        if low in m.name.lower():
            return m.index
    return None

