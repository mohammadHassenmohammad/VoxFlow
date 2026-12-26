"""VoxFlow – AI Voice Typing entry point.

Supports ultra-low-RAM wake-on-key architecture via a single binary:
  --daemon           Tiny ~18 MB pure-Win32 hotkey & tray listener (0% CPU idle)
  --dictate          Short-lived worker spawned on key press; exits immediately when done
  --reprocess-last   Reprocess latest history entry & copy to clipboard, then exit
  --ui [--tab N]     Full PySide6 Dashboard/Settings window; closing frees 100% UI RAM
  (no flags)         Starts --daemon if needed, then opens --ui
"""

from __future__ import annotations

import sys


def _main(argv: list[str]) -> int:
    if "--daemon" in argv:
        from voxflow.app.daemon import run_daemon
        return run_daemon()

    if "--dictate" in argv:
        from voxflow.app.worker import run_dictate_worker
        return run_dictate_worker(argv)

    if "--reprocess-last" in argv:
        from voxflow.app.worker import run_reprocess_last
        return run_reprocess_last()

    # Default / --ui mode: ensure tiny wake daemon is running BEFORE UI checks mutex
    from voxflow.core.ipc import DAEMON_MUTEX_NAME, is_mutex_held, spawn_self

    if "--legacy-monolith" not in argv:
        if not is_mutex_held(DAEMON_MUTEX_NAME):
            spawn_self(["--daemon"])
            import time

            # Wait briefly so the UI sees the live daemon and never installs a duplicate hook/tray
            deadline = time.monotonic() + 1.8
            while time.monotonic() < deadline and not is_mutex_held(DAEMON_MUTEX_NAME):
                time.sleep(0.03)

    from voxflow.app.application import run_app
    return run_app(argv)


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))
