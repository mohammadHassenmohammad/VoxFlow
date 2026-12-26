"""Integration test for Windows clipboard Unicode preservation and headless Qt UI smoke test."""

import os
import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows-only clipboard test")
def test_windows_clipboard_unicode_roundtrip():
    from voxflow.insertion.clipboard import (
        get_clipboard_text,
        restore_clipboard,
        set_clipboard_text,
        snapshot_clipboard,
    )

    original = snapshot_clipboard()
    try:
        sample = "Hello VoxFlow! नमस्ते 🚀\nLine 2 — React.js"
        set_clipboard_text(sample)
        read_back = get_clipboard_text()
        assert "Hello VoxFlow!" in read_back
        assert "नमस्ते" in read_back
        assert "🚀" in read_back
        assert "Line 2" in read_back
    finally:
        if original is not None:
            restore_clipboard(original)


def test_ui_all_pages_and_overlay_construct(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    from PySide6.QtWidgets import QApplication
    from voxflow.app.controller import VoxFlowController
    from voxflow.app.window import VoxFlowWindow

    app = QApplication.instance() or QApplication([])
    ctrl = VoxFlowController()
    try:
        win = VoxFlowWindow(ctrl)
        for i in range(9):
            win.navigate(i)
            app.processEvents()
        ctrl.overlay.show_recording("notepad.exe")
        ctrl.overlay.update_level(0.6, 1.5)
        ctrl.overlay.show_processing("Transcribing…")
        ctrl.overlay.show_success("Inserted (3 words)", "Hello world.", False)
        app.processEvents()
        win.prepare_quit()
        win.close()
    finally:
        ctrl.shutdown()

