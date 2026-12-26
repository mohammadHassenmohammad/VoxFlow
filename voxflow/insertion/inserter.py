"""High-level text insertion orchestrator with fallback & clipboard preservation."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from voxflow.core.constants import INSERT_CLIPBOARD, INSERT_COPY_ONLY, INSERT_SENDINPUT
from voxflow.core.errors import ClipboardError, InsertionError
from voxflow.insertion.clipboard import (
    restore_clipboard,
    set_clipboard_text,
    snapshot_clipboard,
)
from voxflow.insertion.target_context import (
    TargetContext,
    is_same_window_focused,
    is_window_alive,
    restore_focus_if_needed,
)
from voxflow.insertion.windows_input import send_ctrl_v, send_unicode_text

logger = logging.getLogger("voxflow.inserter")


@dataclass(frozen=True)
class InsertionResult:
    """Honest outcome of an insertion attempt."""

    inserted: bool
    copied_to_clipboard: bool
    strategy_used: str
    message: str


class TextInserter:
    """Safely inserts finalized transcription text into the original target window."""

    def insert(
        self,
        text: str,
        target: TargetContext,
        strategy: str = INSERT_CLIPBOARD,
        preserve_clipboard: bool = True,
        restore_delay_ms: int = 220,
        trailing_space: bool = False,
        verify_target_window: bool = True,
        own_pids: set[int] | None = None,
    ) -> InsertionResult:
        if not text:
            return InsertionResult(False, False, strategy, "No text to insert.")

        payload = text + (" " if trailing_space and not text.endswith((" ", "\n")) else "")

        # Copy-only mode
        if strategy == INSERT_COPY_ONLY:
            try:
                set_clipboard_text(payload)
                return InsertionResult(False, True, INSERT_COPY_ONLY, "Copied to clipboard (ready to paste).")
            except ClipboardError as exc:
                return InsertionResult(False, False, INSERT_COPY_ONLY, exc.message)

        # Verify target window is valid and not VoxFlow itself
        if os.name == "nt":
            if own_pids and target.pid in own_pids:
                return self._fallback_copy(
                    payload,
                    "VoxFlow itself was focused; copied text to clipboard instead.",
                )

            if verify_target_window:
                if not target.hwnd or not is_window_alive(target.hwnd):
                    return self._fallback_copy(
                        payload,
                        "Original target window is no longer available. Text copied to clipboard.",
                    )
                if not is_same_window_focused(target):
                    refocused = restore_focus_if_needed(target)
                    time.sleep(0.06)
                    if not refocused or not is_same_window_focused(target):
                        return self._fallback_copy(
                            payload,
                            f"Focus moved away from {target.process_name or 'target app'}. Text preserved in clipboard to avoid inserting into the wrong app.",
                        )

        # Strategy 1: Direct Unicode SendInput
        if strategy == INSERT_SENDINPUT:
            try:
                send_unicode_text(payload)
                logger.info("Inserted %d chars via SendInput into '%s'.", len(payload), target.process_name)
                return InsertionResult(True, False, INSERT_SENDINPUT, f"Inserted into {target.process_name or 'active app'}.")
            except InsertionError as exc:
                logger.warning("SendInput failed (%s); falling back to clipboard paste.", exc.message)
                strategy = INSERT_CLIPBOARD

        # Strategy 2: Clipboard-based Ctrl+V paste with safe preservation & restore
        saved = snapshot_clipboard() if preserve_clipboard else None
        try:
            set_clipboard_text(payload)
        except ClipboardError as exc:
            # Try SendInput as recovery when clipboard is locked
            try:
                send_unicode_text(payload)
                return InsertionResult(True, False, INSERT_SENDINPUT, "Clipboard busy; inserted via direct typing.")
            except InsertionError:
                return InsertionResult(False, False, strategy, exc.message)

        # Brief settle so target app sees updated clipboard sequence
        time.sleep(0.04)

        try:
            send_ctrl_v()
        except InsertionError as exc:
            # Keep our transcription on the clipboard so user can press Ctrl+V!
            return InsertionResult(False, True, INSERT_COPY_ONLY, f"{exc.message} Text preserved on clipboard.")

        # Restore previous clipboard contents only after target app finishes reading paste
        if preserve_clipboard and saved is not None:
            delay_s = max(0.12, min(1.5, restore_delay_ms / 1000.0))
            time.sleep(delay_s)
            restore_clipboard(saved)

        logger.info("Inserted %d chars via clipboard into '%s'.", len(payload), target.process_name)
        return InsertionResult(
            True,
            False,
            INSERT_CLIPBOARD,
            f"Inserted into {target.process_name or 'active app'}.",
        )

    @staticmethod
    def _fallback_copy(text: str, reason: str) -> InsertionResult:
        try:
            set_clipboard_text(text)
            return InsertionResult(False, True, INSERT_COPY_ONLY, reason)
        except ClipboardError as exc:
            return InsertionResult(False, False, INSERT_COPY_ONLY, f"{reason} (Clipboard error: {exc.message})")

