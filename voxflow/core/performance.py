"""Performance profiles resolving optimal inference & UI settings."""

from __future__ import annotations

from dataclasses import dataclass

from voxflow.core.constants import (
    PERF_BALANCED,
    PERF_BATTERY_SAVER,
    PERF_PERFORMANCE,
)
from voxflow.core.hardware_detection import HardwareInfo, detect_hardware


@dataclass(frozen=True)
class RuntimeProfile:
    """Resolved execution settings for the active performance mode."""

    mode: str
    device: str  # "cpu" or "cuda"
    compute_type: str  # e.g., "int8", "int8_float16", "float16"
    cpu_threads: int
    beam_size: int
    idle_unload_seconds: int  # 0 = keep loaded
    animations_enabled: bool
    dashboard_poll_ms: int
    description: str


def resolve_runtime_profile(
    mode: str,
    hw: HardwareInfo | None = None,
    beam_size_override: int = 0,
    idle_unload_override: int = -1,
) -> RuntimeProfile:
    """Compute real inference parameters for the selected performance mode."""
    hw = hw or detect_hardware()
    physical = max(1, hw.cpu_cores_physical)

    if mode == PERF_BATTERY_SAVER:
        device = "cpu"
        compute_type = "int8"
        cpu_threads = max(1, min(4, physical // 2 + 1))
        beam_size = 1
        idle_unload = 15  # release RAM immediately after dictation
        animations = False
        poll_ms = 4000
        desc = "CPU int8 • No GPU wake-ups • Low polling • Instant memory release"
    elif mode == PERF_PERFORMANCE:
        if hw.cuda_available:
            device = "cuda"
            compute_type = "int8_float16" if hw.gpu_vram_mb and hw.gpu_vram_mb <= 4500 else "float16"
            cpu_threads = max(2, physical)
            beam_size = 5
            idle_unload = 180
            desc = f"CUDA {compute_type} ({hw.gpu_name or 'GPU'}) • High accuracy beam"
        else:
            device = "cpu"
            compute_type = "int8"
            cpu_threads = max(2, physical)
            beam_size = 4
            idle_unload = 120
            desc = "CPU int8 (All cores; no CUDA runtime detected) • Higher beam"
        animations = True
        poll_ms = 1500
    else:
        # Balanced (default)
        use_gpu = hw.cuda_available and (hw.on_battery is not True)
        if use_gpu:
            device = "cuda"
            compute_type = "int8_float16"
            cpu_threads = max(2, min(4, physical))
            beam_size = 2
            idle_unload = 45
            desc = f"Auto CUDA ({compute_type}) on AC power • Switches to CPU on battery"
        else:
            device = "cpu"
            compute_type = "int8"
            cpu_threads = max(2, min(8, physical))
            beam_size = 3  # Accurate decoding for verbatim speech & Indian English
            idle_unload = 30
            if hw.cuda_available and hw.on_battery:
                desc = "Auto CPU int8 (on battery power) • Accurate beam=3 decoding"
            else:
                desc = "Auto CPU int8 • Accurate beam=3 decoding, low RAM"
        animations = True
        poll_ms = 2500

    if beam_size_override and beam_size_override > 0:
        beam_size = max(1, min(8, int(beam_size_override)))
    if idle_unload_override is not None and idle_unload_override >= 0:
        idle_unload = int(idle_unload_override)

    return RuntimeProfile(
        mode=mode if mode in (PERF_BATTERY_SAVER, PERF_BALANCED, PERF_PERFORMANCE) else PERF_BALANCED,
        device=device,
        compute_type=compute_type,
        cpu_threads=cpu_threads,
        beam_size=beam_size,
        idle_unload_seconds=idle_unload,
        animations_enabled=animations,
        dashboard_poll_ms=poll_ms,
        description=desc,
    )


def fast_resolve_runtime_profile(
    mode: str,
    beam_size_override: int = 0,
    idle_unload_override: int = 0,
) -> RuntimeProfile:
    """Ultra-fast (<1 ms) profile resolver for the dictation worker.

    Skips slow `nvidia-smi` subprocess and registry queries; probes CUDA 12
    runtime DLLs directly via ctypes only when needed.
    """
    import ctypes
    import os
    import psutil
    from voxflow.core.hardware_detection import get_battery_status

    physical = max(1, psutil.cpu_count(logical=False) or 4)
    cuda_ready = False
    if mode != PERF_BATTERY_SAVER and os.name == "nt":
        try:
            ctypes.WinDLL("cublas64_12.dll")
            ctypes.WinDLL("cublasLt64_12.dll")
            cuda_ready = True
        except OSError:
            cuda_ready = False

    on_batt, _ = get_battery_status()
    if mode == PERF_BATTERY_SAVER:
        device, compute_type, threads, beam = "cpu", "int8", max(1, min(4, physical // 2 + 1)), 1
    elif mode == PERF_PERFORMANCE:
        if cuda_ready:
            device, compute_type, threads, beam = "cuda", "int8_float16", max(2, physical), 4
        else:
            device, compute_type, threads, beam = "cpu", "int8", max(2, physical), 3
    else:
        if cuda_ready and on_batt is not True:
            device, compute_type, threads, beam = "cuda", "int8_float16", max(2, min(4, physical)), 3
        else:
            device, compute_type, threads, beam = "cpu", "int8", max(2, min(8, physical)), 3

    if beam_size_override and beam_size_override > 0:
        beam = max(1, min(8, int(beam_size_override)))
    return RuntimeProfile(
        mode=mode,
        device=device,
        compute_type=compute_type,
        cpu_threads=threads,
        beam_size=beam,
        idle_unload_seconds=max(0, int(idle_unload_override)),
        animations_enabled=mode != PERF_BATTERY_SAVER,
        dashboard_poll_ms=2500,
        description=f"Fast {device.upper()} {compute_type}",
    )

