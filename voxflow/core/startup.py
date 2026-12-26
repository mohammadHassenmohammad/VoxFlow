"""Optional Windows startup registration (never enabled without user consent)."""

from __future__ import annotations

import logging
import os
import sys

from voxflow.core.constants import APP_NAME

logger = logging.getLogger("voxflow.startup")
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _build_launch_command() -> str:
    """Build the command line that launches the ultra-lightweight wake daemon on login."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --daemon'
    python_exe = sys.executable
    # Prefer pythonw.exe if available so no console flashes on startup
    if python_exe.lower().endswith("python.exe"):
        pythonw = python_exe[:-10] + "pythonw.exe"
        if os.path.exists(pythonw):
            python_exe = pythonw
    main_script = os.path.abspath(sys.argv[0])
    return f'"{python_exe}" "{main_script}" --daemon'


def is_startup_enabled() -> bool:
    """Check whether VoxFlow is currently registered in Windows startup."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.debug("Could not read startup key: %s", exc)
        return False


def set_startup_enabled(enabled: bool) -> bool:
    """Enable or disable VoxFlow launch at Windows user login."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                cmd = _build_launch_command()
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
                logger.info("Enabled Windows startup entry: %s", cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                    logger.info("Removed Windows startup entry.")
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        logger.warning("Failed to update Windows startup entry: %s", exc)
        return False

