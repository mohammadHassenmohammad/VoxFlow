"""Qt Dashboard/Settings UI bootstrap.

When the lightweight `--daemon` process is running, this UI window:
  - Does NOT install a duplicate global keyboard hook or duplicate tray icon.
  - Notifies `--daemon` via WM_APP_RELOAD_SHORTCUTS whenever shortcuts/mode change.
  - Exits cleanly when closed, immediately freeing 100% of PySide6/Qt RAM back to Windows
    while the ~18 MB daemon stays asleep ready to wake on your hotkey.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys

from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from voxflow.app.controller import VoxFlowController
from voxflow.app.tray import VoxFlowTray
from voxflow.app.window import VoxFlowWindow
from voxflow.core.constants import APP_ID, APP_NAME, APP_TITLE
from voxflow.core.ipc import (
    DAEMON_MUTEX_NAME,
    UI_MUTEX_NAME,
    WM_APP_RELOAD_SHORTCUTS,
    acquire_mutex,
    close_handle,
    is_mutex_held,
    post_daemon_message,
)
from voxflow.core.logging_config import setup_logging
from voxflow.ui.icons import create_app_icon
from voxflow.ui.theme import APP_STYLESHEET

logger = logging.getLogger("voxflow.app")


def _set_windows_app_id() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _parse_tab_arg(argv: list[str]) -> int:
    if "--tab" in argv:
        idx = argv.index("--tab")
        if idx + 1 < len(argv):
            try:
                return max(0, min(8, int(argv[idx + 1])))
            except ValueError:
                pass
    return 0


def run_app(argv: list[str] | None = None) -> int:
    """Launch VoxFlow Dashboard/Settings UI (exits cleanly when closed in daemon mode)."""
    args = argv if argv is not None else sys.argv
    setup_logging()
    _set_windows_app_id()

    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setStyleSheet(APP_STYLESHEET)
    app.setWindowIcon(create_app_icon("idle", size=64))

    ui_mutex = acquire_mutex(UI_MUTEX_NAME)
    if ui_mutex is None:
        # UI already open; bring it to front instead of spawning duplicates
        if os.name == "nt":
            hwnd = ctypes.windll.user32.FindWindowW(None, APP_TITLE)
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(hwnd)
        return 0

    daemon_active = ("--legacy-monolith" not in args) and is_mutex_held(DAEMON_MUTEX_NAME)
    # In daemon mode, closing the window exits this UI process cleanly to free all Qt RAM!
    app.setQuitOnLastWindowClosed(daemon_active)

    controller = VoxFlowController()
    window = VoxFlowWindow(controller)
    tray: VoxFlowTray | None = None

    def show_window(tab_index: int | None = None) -> None:
        if tab_index is not None:
            window.navigate(tab_index)
        window.show()
        window.raise_()
        window.activateWindow()

    def quit_ui() -> None:
        logger.info("Closing VoxFlow UI (daemon_active=%s).", daemon_active)
        window.prepare_quit()
        if tray is not None:
            tray.hide()
        controller.shutdown()
        app.quit()

    if daemon_active:
        # Let the tiny Win32 daemon own the tray icon & global hotkey hook
        window.prepare_quit()
        controller.shortcuts_updated.connect(lambda: post_daemon_message(WM_APP_RELOAD_SHORTCUTS))
        controller.settings.subscribe(
            lambda k, _v: post_daemon_message(WM_APP_RELOAD_SHORTCUTS)
            if k in ("shortcuts", "recording_mode", "overlay_enabled")
            else None
        )
        controller.metrics_timer.start()
        app.aboutToQuit.connect(controller.shutdown)
    else:
        tray = VoxFlowTray(app)
        tray.open_requested.connect(lambda: show_window(None))
        tray.start_recording_requested.connect(controller.start_dictation)
        tray.stop_recording_requested.connect(lambda: controller.stop_dictation(reason="tray"))
        tray.reprocess_requested.connect(controller.reprocess_latest_to_clipboard)
        tray.settings_requested.connect(lambda: show_window(8))
        tray.exit_requested.connect(quit_ui)

        controller.open_window_requested.connect(lambda: show_window(None))
        controller.open_settings_requested.connect(lambda: show_window(8))
        controller.state_changed.connect(tray.set_state)
        controller.toast_error.connect(
            lambda title, msg: tray.showMessage(title, msg, QSystemTrayIcon.MessageIcon.Warning, 4500)
            if bool(controller.settings.get("show_notifications", True))
            else None
        )
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray.show()
        controller.start_background_services()

    initial_tab = _parse_tab_arg(args)
    start_min = ("--minimized" in args) and (not daemon_active)
    if not start_min:
        show_window(initial_tab)

    logger.info("VoxFlow UI started (daemon_active=%s, tab=%d).", daemon_active, initial_tab)
    try:
        return int(app.exec())
    finally:
        close_handle(ui_mutex)
