"""Keyboard Shortcuts page: customization, conflict detection, and live testing."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import (
    ACTION_CANCEL,
    ACTION_OPEN_APP,
    ACTION_OPEN_SETTINGS,
    ACTION_REPROCESS,
    ACTION_START,
    ACTION_STOP,
    ACTION_TOGGLE,
    SHORTCUT_ACTION_LABELS,
)
from voxflow.shortcuts.conflict_detector import format_shortcut, normalize_key_name
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import make_card, make_key_badge, make_page_header, make_scroll_page

_ACTION_ORDER = [
    ACTION_START,
    ACTION_TOGGLE,
    ACTION_STOP,
    ACTION_CANCEL,
    ACTION_REPROCESS,
    ACTION_OPEN_APP,
    ACTION_OPEN_SETTINGS,
]

_QT_KEY_MAP = {
    Qt.Key.Key_Space: "Space",
    Qt.Key.Key_Return: "Enter",
    Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Escape: "Escape",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home",
    Qt.Key.Key_End: "End",
    Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_Comma: ",",
    Qt.Key.Key_Period: ".",
    Qt.Key.Key_Slash: "/",
    Qt.Key.Key_Semicolon: ";",
    Qt.Key.Key_Apostrophe: "'",
    Qt.Key.Key_Minus: "-",
    Qt.Key.Key_Equal: "=",
    Qt.Key.Key_BracketLeft: "[",
    Qt.Key.Key_BracketRight: "]",
    Qt.Key.Key_Backslash: "\\",
    Qt.Key.Key_QuoteLeft: "Backtick",
}


class ShortcutCaptureDialog(QDialog):
    """Captures a user's key chord with real-time conflict preview."""

    def __init__(self, action: str, current_combo: str, shortcut_manager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._action = action
        self._sm = shortcut_manager
        self._captured = current_combo
        self.setWindowTitle("Set Keyboard Shortcut")
        self.setMinimumWidth(420)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(20, 20, 20, 20)

        lbl = QLabel(f"Press your desired shortcut for:\n<b>{SHORTCUT_ACTION_LABELS.get(action, action)}</b>")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        self._preview = QLabel(current_combo or "Press keys now…")
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumHeight(52)
        self._preview.setStyleSheet(
            f"background: {PALETTE['bg_input']}; border: 1px solid {PALETTE['accent']}; "
            f"border-radius: 10px; font-size: 16px; font-weight: 700; color: {PALETTE['accent']};"
        )
        lay.addWidget(self._preview)

        self._conflict_lbl = QLabel("Tip: Include Ctrl, Alt, or Shift to avoid conflicts with typing.")
        self._conflict_lbl.setWordWrap(True)
        self._conflict_lbl.setObjectName("MutedText")
        lay.addWidget(self._conflict_lbl)

        btns = QHBoxLayout()
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        self._save_btn = QPushButton("Save Shortcut")
        self._save_btn.setObjectName("PrimaryButton")
        self._save_btn.clicked.connect(self.accept)
        btns.addWidget(clear_btn)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(self._save_btn)
        lay.addLayout(btns)

        self._check_conflicts(current_combo)

    @property
    def selected_combo(self) -> str:
        return self._captured

    def _clear(self) -> None:
        self._captured = ""
        self._preview.setText("Disabled (Unset)")
        self._check_conflicts("")

    def _check_conflicts(self, combo: str) -> None:
        conflicts = self._sm.validate(self._action, combo)
        if not conflicts:
            self._conflict_lbl.setText("No conflicts detected." if combo else "Shortcut disabled.")
            self._conflict_lbl.setStyleSheet(f"color: {PALETTE['success']}; font-size: 12px;")
            self._save_btn.setEnabled(True)
            return

        msgs = [f"[{c.severity.upper()}] {c.message}" for c in conflicts]
        self._conflict_lbl.setText("\n".join(msgs))
        has_blocker = any(c.severity in ("critical", "duplicate") for c in conflicts)
        color = PALETTE["danger"] if has_blocker else PALETTE["warning"]
        self._conflict_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
        self._save_btn.setEnabled(not has_blocker)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_unknown):
            return

        mods: set[str] = set()
        qt_mods = event.modifiers()
        if qt_mods & Qt.KeyboardModifier.ControlModifier:
            mods.add("Ctrl")
        if qt_mods & Qt.KeyboardModifier.AltModifier:
            mods.add("Alt")
        if qt_mods & Qt.KeyboardModifier.ShiftModifier:
            mods.add("Shift")
        if qt_mods & Qt.KeyboardModifier.MetaModifier:
            mods.add("Win")

        if key in _QT_KEY_MAP:
            kname = _QT_KEY_MAP[key]
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
            kname = f"F{key - Qt.Key.Key_F1 + 1}"
        elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            kname = chr(key)
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            kname = chr(key)
        else:
            text = event.text().strip()
            kname = normalize_key_name(text) if text else ""

        if not kname:
            return

        combo = format_shortcut(mods, kname)
        self._captured = combo
        self._preview.setText(combo)
        self._check_conflicts(combo)
        event.accept()


class ShortcutsPage(QWidget):
    """Displays and edits all global shortcuts with live hook testing."""

    _test_event_sig = Signal(str)

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._testing = False
        self._badges: dict[str, QLabel] = {}
        self._warnings: dict[str, QLabel] = {}
        self._test_event_sig.connect(self._on_test_key)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Keyboard Shortcuts",
                "Customize global hotkeys that work across all Windows applications, with conflict detection and live testing.",
            )
        )

        card, card_lay = make_card()
        for action in _ACTION_ORDER:
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 6, 0, 6)
            row.setSpacing(12)

            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            lbl = QLabel(SHORTCUT_ACTION_LABELS.get(action, action))
            lbl.setStyleSheet("font-weight: 500;")
            warn = QLabel("")
            warn.setWordWrap(True)
            warn.setStyleSheet(f"color: {PALETTE['warning']}; font-size: 11px;")
            warn.hide()
            text_col.addWidget(lbl)
            text_col.addWidget(warn)

            badge = make_key_badge("")
            badge.setMinimumWidth(140)
            edit_btn = QPushButton("Change")
            edit_btn.clicked.connect(lambda _=False, a=action: self._edit_shortcut(a))

            row.addLayout(text_col, 1)
            row.addWidget(badge, 0)
            row.addWidget(edit_btn, 0)
            card_lay.addWidget(row_w)

            self._badges[action] = badge
            self._warnings[action] = warn

        footer = QHBoxLayout()
        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.clicked.connect(self._reset_defaults)
        footer.addStretch(1)
        footer.addWidget(reset_btn)
        card_lay.addLayout(footer)
        lay.addWidget(card)

        # Live shortcut tester using the real global keyboard hook
        test_card, test_lay = make_card()
        t = QLabel("Live Global Shortcut Tester")
        t.setObjectName("SectionTitle")
        test_lay.addWidget(t)
        desc = QLabel(
            "Verify that Windows delivers your shortcut globally (even while another app is focused)."
        )
        desc.setObjectName("MutedText")
        desc.setWordWrap(True)
        test_lay.addWidget(desc)

        test_row = QHBoxLayout()
        self._test_btn = QPushButton("Start Listening Test")
        self._test_btn.clicked.connect(self._toggle_test)
        self._test_out = QLabel("Test inactive.")
        self._test_out.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-weight: 600;")
        test_row.addWidget(self._test_btn)
        test_row.addSpacing(12)
        test_row.addWidget(self._test_out, 1)
        test_lay.addLayout(test_row)
        lay.addWidget(test_card)

        lay.addStretch(1)

    def _edit_shortcut(self, action: str) -> None:
        self._stop_test_if_running()
        current = self._ctrl.shortcuts.get(action)
        self._ctrl.shortcuts.pause(True)
        try:
            dlg = ShortcutCaptureDialog(action, current, self._ctrl.shortcuts, self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                conflicts = self._ctrl.shortcuts.set_shortcut(action, dlg.selected_combo, allow_warning=True)
                blockers = [c for c in conflicts if c.severity in ("critical", "duplicate")]
                if blockers:
                    QMessageBox.warning(self, "Shortcut Conflict", "\n".join(c.message for c in blockers))
                self.refresh()
                self._ctrl.notify_shortcuts_updated()
        finally:
            self._ctrl.shortcuts.pause(False)

    def _reset_defaults(self) -> None:
        reply = QMessageBox.question(
            self,
            "Reset Shortcuts",
            "Restore all global keyboard shortcuts to their default bindings?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._ctrl.shortcuts.reset_defaults()
            self.refresh()
            self._ctrl.notify_shortcuts_updated()

    def _toggle_test(self) -> None:
        if self._testing:
            self._stop_test_if_running()
        else:
            self._testing = True
            self._ctrl.shortcuts.pause(True)
            self._ctrl.shortcuts.set_test_callback(lambda combo, is_down: self._test_event_sig.emit(combo))
            self._test_btn.setText("Stop Test")
            self._test_out.setText("Listening… Press any shortcut combination anywhere on Windows.")
            self._test_out.setStyleSheet(f"color: {PALETTE['accent']}; font-weight: 600;")

    def _stop_test_if_running(self) -> None:
        if self._testing:
            self._testing = False
            self._ctrl.shortcuts.set_test_callback(None)
            self._ctrl.shortcuts.pause(False)
            self._test_btn.setText("Start Listening Test")
            self._test_out.setText("Test stopped.")
            self._test_out.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-weight: 600;")

    def _on_test_key(self, combo: str) -> None:
        matches = [
            SHORTCUT_ACTION_LABELS.get(a, a)
            for a, c in self._ctrl.shortcuts.get_all().items()
            if c and c.lower() == combo.lower()
        ]
        if matches:
            self._test_out.setText(f"Detected: {combo}  →  Matches: {', '.join(matches)}")
            self._test_out.setStyleSheet(f"color: {PALETTE['success']}; font-weight: 600;")
        else:
            self._test_out.setText(f"Detected: {combo}")
            self._test_out.setStyleSheet(f"color: {PALETTE['text_primary']}; font-weight: 600;")

    def refresh(self) -> None:
        all_sc = self._ctrl.shortcuts.get_all()
        for action in _ACTION_ORDER:
            combo = all_sc.get(action, "")
            self._badges[action].setText(combo or "Unset")
            conflicts = self._ctrl.shortcuts.validate(action, combo)
            if conflicts:
                self._warnings[action].setText("⚠ " + " • ".join(c.message for c in conflicts))
                self._warnings[action].show()
            else:
                self._warnings[action].hide()

