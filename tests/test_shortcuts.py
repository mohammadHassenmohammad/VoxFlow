"""Tests for shortcut parsing, normalization, and conflict detection."""

from voxflow.core.constants import ACTION_OPEN_APP, ACTION_START, ACTION_TOGGLE, DEFAULT_SHORTCUTS
from voxflow.shortcuts.conflict_detector import detect_conflicts, format_shortcut, parse_shortcut


def test_parse_shortcut_canonical_order():
    parsed = parse_shortcut("alt + ctrl + spacebar")
    assert parsed is not None
    assert parsed.display == "Ctrl+Alt+Space"
    assert parsed.modifiers == ("Ctrl", "Alt")
    assert parsed.key == "Space"
    assert parsed.vk == 0x20


def test_parse_invalid_shortcut():
    assert parse_shortcut("") is None
    assert parse_shortcut("Ctrl+NotAKeyXYZ") is None


def test_format_shortcut():
    assert format_shortcut({"Shift", "Ctrl"}, "v") == "Ctrl+Shift+V"
    assert format_shortcut({"Win", "Shift"}, "V") == "Shift+Win+V"


def test_conflict_detection_critical_os():
    conflicts = detect_conflicts("Ctrl+Alt+Delete", ACTION_START, DEFAULT_SHORTCUTS)
    assert any(c.severity == "critical" for c in conflicts)

    copy_conflicts = detect_conflicts("Ctrl+C", ACTION_START, DEFAULT_SHORTCUTS)
    assert any(c.severity == "critical" for c in copy_conflicts)


def test_conflict_detection_warning_common_app():
    conflicts = detect_conflicts("Ctrl+F", ACTION_START, DEFAULT_SHORTCUTS)
    assert any(c.severity == "warning" for c in conflicts)


def test_conflict_detection_duplicate_action():
    conflicts = detect_conflicts(DEFAULT_SHORTCUTS[ACTION_TOGGLE], ACTION_START, DEFAULT_SHORTCUTS)
    assert any(c.severity == "duplicate" for c in conflicts)


def test_conflict_detection_clean_default():
    conflicts = detect_conflicts("Ctrl+Alt+Space", ACTION_START, DEFAULT_SHORTCUTS)
    assert conflicts == []


def test_conflict_detection_bare_letter_warning():
    conflicts = detect_conflicts("X", ACTION_OPEN_APP, DEFAULT_SHORTCUTS)
    assert any(c.severity == "warning" for c in conflicts)


def test_set_shortcuts_preserves_currently_held_action():
    from voxflow.shortcuts.global_hotkeys import GlobalHotkeyListener

    listener = GlobalHotkeyListener(lambda _a: None, lambda _a: None)
    listener.set_shortcuts({"start_recording": "Ctrl+Alt+Space", "toggle_recording": "Ctrl+Shift+Space"})
    listener._active_actions.add("start_recording")
    # Reloading identical binding mid-hold MUST NOT wipe active_actions (prevents stuck Listening!)
    listener.set_shortcuts({"start_recording": "Ctrl+Alt+Space", "toggle_recording": "Ctrl+Shift+Space"})
    assert "start_recording" in listener._active_actions
    # Changing the binding itself clears that action cleanly
    listener.set_shortcuts({"start_recording": "Ctrl+Shift+V"})
    assert "start_recording" not in listener._active_actions


def test_are_hold_modifiers_down_ignores_swallowed_main_key(monkeypatch):
    """Regression test: swallowed VK_SPACE always reads 0 in GetAsyncKeyState.

    Worker must ONLY check modifier keys (Ctrl/Alt/Shift/Win) so Hold-to-Talk
    never falsely stops 45 ms after starting!
    """
    import ctypes
    from voxflow.app import worker

    # Simulate Ctrl (0x11) and Alt (0x12) HELD, Space (0x20) reads 0 because hook swallowed it
    held = {0x11, 0xA2, 0x12, 0xA4}

    class _FakeUser32:
        def GetAsyncKeyState(self, vk):
            return -32768 if vk in held else 0

    class _FakeFn:
        def __call__(self, vk):
            return -32768 if vk in held else 0
        argtypes = None
        restype = None

    monkeypatch.setattr(ctypes.windll.user32, "GetAsyncKeyState", _FakeFn())
    assert worker._are_hold_modifiers_down("Ctrl+Alt+Space") is True

    # Releasing Alt MUST return False so Hold-to-Talk stops immediately
    held.discard(0x12)
    held.discard(0xA4)
    assert worker._are_hold_modifiers_down("Ctrl+Alt+Space") is False

