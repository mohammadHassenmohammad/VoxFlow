"""Real hardware detection: CPU, RAM, NVIDIA GPU, CUDA, and battery status."""

from __future__ import annotations

import ctypes
import logging
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional

import psutil

logger = logging.getLogger("voxflow.hardware")


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


@dataclass
class HardwareInfo:
    """Snapshot of detected system hardware capabilities."""

    cpu_name: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_mb: int
    ram_available_mb: int
    gpu_name: str
    gpu_vram_mb: int
    gpu_driver: str
    cuda_available: bool
    cuda_device_count: int
    cuda_note: str
    on_battery: Optional[bool]
    battery_percent: Optional[int]
    os_version: str
    python_version: str


def _detect_cpu_name() -> str:
    """Read CPU brand string cleanly without slow WMI/CIM calls."""
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if name:
                    return str(name).strip()
        except OSError:
            pass
    return platform.processor() or "Unknown CPU"


def _detect_nvidia_gpu() -> tuple[str, int, str]:
    """Query nvidia-smi if present; returns (name, vram_mb, driver)."""
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return ("", 0, "")
    try:
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        out = subprocess.check_output(
            [
                nvidia_smi,
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=creationflags,
            text=True,
        ).strip()
        if not out:
            return ("", 0, "")
        first_line = out.splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) >= 3:
            name = parts[0]
            try:
                vram_mb = int(float(parts[1]))
            except ValueError:
                vram_mb = 0
            driver = parts[2]
            return (name, vram_mb, driver)
    except Exception as exc:
        logger.debug("nvidia-smi check skipped: %s", exc)
    return ("", 0, "")


def _check_cuda_runtime_dlls() -> tuple[bool, str]:
    """Verify required CUDA 12 runtime DLLs are actually loadable on Windows."""
    if os.name != "nt":
        return (True, "")
    missing = []
    for dll in ("cublas64_12.dll", "cublasLt64_12.dll"):
        try:
            ctypes.WinDLL(dll)
        except OSError:
            missing.append(dll)
    if missing:
        return (False, f"Missing CUDA runtime DLL(s): {', '.join(missing)}")
    return (True, "")


def _detect_ctranslate2_cuda() -> tuple[bool, int, str]:
    """Check whether CTranslate2 can actually run on a CUDA device."""
    try:
        import ctranslate2

        count = int(ctranslate2.get_cuda_device_count())
        if count > 0:
            dlls_ok, dll_note = _check_cuda_runtime_dlls()
            if not dlls_ok:
                return (
                    False,
                    count,
                    f"NVIDIA GPU detected, but {dll_note}. Using fast CPU int8 mode automatically.",
                )
            try:
                supported = ctranslate2.get_supported_compute_types("cuda")
                note = f"Supported CUDA compute types: {', '.join(sorted(supported))}"
            except Exception:
                note = "CUDA device detected by CTranslate2."
            return (True, count, note)
        return (False, 0, "CTranslate2 did not detect an active CUDA runtime device.")
    except ImportError:
        return (False, 0, "CTranslate2 not installed.")
    except Exception as exc:
        return (False, 0, f"CUDA probe failed: {exc}")


def get_battery_status() -> tuple[Optional[bool], Optional[int]]:
    """Return (on_battery, battery_percent) using Win32 GetSystemPowerStatus."""
    if os.name == "nt":
        try:
            status = _SYSTEM_POWER_STATUS()
            ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
            if ok:
                if status.BatteryFlag == 128:  # No system battery
                    return (False, None)
                on_battery = status.ACLineStatus == 0
                pct = int(status.BatteryLifePercent)
                if pct < 0 or pct > 100:
                    pct = None
                return (on_battery, pct)
        except Exception:
            pass
    try:
        batt = psutil.sensors_battery()
        if batt is not None:
            return (not batt.power_plugged, int(round(batt.percent)))
    except Exception:
        pass
    return (None, None)


_CACHED_HW: Optional[HardwareInfo] = None


def detect_hardware(force_refresh: bool = False) -> HardwareInfo:
    """Detect CPU, RAM, GPU, CUDA availability, and battery status."""
    global _CACHED_HW
    if _CACHED_HW is not None and not force_refresh:
        # Refresh dynamic fields cheaply
        vm = psutil.virtual_memory()
        on_batt, batt_pct = get_battery_status()
        _CACHED_HW.ram_available_mb = int(vm.available / (1024 * 1024))
        _CACHED_HW.on_battery = on_batt
        _CACHED_HW.battery_percent = batt_pct
        return _CACHED_HW

    vm = psutil.virtual_memory()
    gpu_name, gpu_vram_mb, gpu_driver = _detect_nvidia_gpu()
    cuda_ok, cuda_count, cuda_note = _detect_ctranslate2_cuda()
    if not gpu_name and cuda_ok:
        gpu_name = "NVIDIA CUDA GPU"

    on_batt, batt_pct = get_battery_status()
    info = HardwareInfo(
        cpu_name=_detect_cpu_name(),
        cpu_cores_physical=psutil.cpu_count(logical=False) or 2,
        cpu_cores_logical=psutil.cpu_count(logical=True) or 4,
        ram_total_mb=int(vm.total / (1024 * 1024)),
        ram_available_mb=int(vm.available / (1024 * 1024)),
        gpu_name=gpu_name,
        gpu_vram_mb=gpu_vram_mb,
        gpu_driver=gpu_driver,
        cuda_available=cuda_ok,
        cuda_device_count=cuda_count,
        cuda_note=cuda_note,
        on_battery=on_batt,
        battery_percent=batt_pct,
        os_version=f"{platform.system()} {platform.release()} ({platform.version()})",
        python_version=platform.python_version(),
    )
    _CACHED_HW = info
    return info


def get_process_metrics() -> dict[str, float]:
    """Return actual current VoxFlow process CPU % and RAM usage in MB."""
    proc = psutil.Process(os.getpid())
    try:
        rss_mb = proc.memory_info().rss / (1024 * 1024)
    except Exception:
        rss_mb = 0.0
    try:
        cpu_pct = proc.cpu_percent(interval=None)
    except Exception:
        cpu_pct = 0.0
    try:
        sys_ram = psutil.virtual_memory()
        sys_ram_pct = float(sys_ram.percent)
    except Exception:
        sys_ram_pct = 0.0
    try:
        sys_cpu_pct = float(psutil.cpu_percent(interval=None))
    except Exception:
        sys_cpu_pct = 0.0
    return {
        "process_ram_mb": round(rss_mb, 1),
        "process_cpu_pct": round(cpu_pct, 1),
        "system_cpu_pct": round(sys_cpu_pct, 1),
        "system_ram_pct": round(sys_ram_pct, 1),
    }


def get_disk_free_mb(path_str: str) -> int:
    """Return free disk space in MB for the drive containing path_str."""
    try:
        usage = shutil.disk_usage(path_str)
        return int(usage.free / (1024 * 1024))
    except Exception:
        return 0

