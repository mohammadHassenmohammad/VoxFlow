"""High-level shortcut manager combining persistence, validation, and live hook updates."""

from __future__ import annotations

import logging
from typing import Callable, Dict, List

from voxflow.core.constants import DEFAULT_SHORTCUTS
from voxflow.database.settings import SettingsStore
from voxflow.shortcuts.conflict_detector import ConflictInfo, detect_conflicts, parse_shortcut
from voxflow.shortcuts.global_hotkeys import GlobalHotkeyListener

logger = logging.getLogger("voxflow.shortcut_manager")


class ShortcutManager:
    """Manages global shortcut configuration, conflict detection, and hook lifecycle."""

    def __init__(
        self,
        settings: SettingsStore,
        on_action_press: Callable[[str], None],
        on_action_release: Callable[[str], None],
        is_recording_provider: Callable[[], bool] | None = None,
    ) -> None:
        self._settings = settings
        self._listener = GlobalHotkeyListener(
            on_action_press=on_action_press,
            on_action_release=on_action_release,
            is_recording_provider=is_recording_provider,
        )
        self._listener.set_shortcuts(self.get_all())

    def start(self) -> bool:
        return self._listener.start()

    def stop(self) -> None:
        self._listener.stop()

    def pause(self, paused: bool) -> None:
        self._listener.set_paused(paused)

    def set_test_callback(self, cb: Callable[[str, bool], None] | None) -> None:
        self._listener.set_test_callback(cb)

    def get_all(self) -> Dict[str, str]:
        raw = self._settings.get("shortcuts", dict(DEFAULT_SHORTCUTS))
        merged = dict(DEFAULT_SHORTCUTS)
        if isinstance(raw, dict):
            for k, v in raw.items():
                merged[str(k)] = str(v or "")
        return merged

    def get(self, action: str) -> str:
        return self.get_all().get(action, "")

    def validate(self, action: str, combo: str) -> List[ConflictInfo]:
        if not combo.strip():
            return []
        parsed = parse_shortcut(combo)
        if not parsed:
            return [
                ConflictInfo(
                    severity="critical",
                    combo=combo,
                    message=f"'{combo}' is not a valid shortcut combination.",
                )
            ]
        return detect_conflicts(parsed.display, action, self.get_all())

    def set_shortcut(self, action: str, combo: str, allow_warning: bool = True) -> List[ConflictInfo]:
        """Validate, persist, and immediately activate a shortcut binding."""
        combo = combo.strip()
        conflicts = self.validate(action, combo)
        blockers = [c for c in conflicts if c.severity in ("critical", "duplicate")]
        if blockers:
            return conflicts
        if not allow_warning and any(c.severity == "warning" for c in conflicts):
            return conflicts

        normalized = ""
        if combo:
            parsed = parse_shortcut(combo)
            normalized = parsed.display if parsed else combo

        current = self.get_all()
        current[action] = normalized
        self._settings.set("shortcuts", current)
        self._listener.set_shortcuts(current)
        logger.info("Shortcut for '%s' set to '%s'.", action, normalized or "<disabled>")
        return conflicts

    def reset_defaults(self) -> None:
        defaults = dict(DEFAULT_SHORTCUTS)
        self._settings.set("shortcuts", defaults)
        self._listener.set_shortcuts(defaults)
        logger.info("Shortcuts reset to defaults.")

