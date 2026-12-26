"""Shortcut parsing, normalization, and Windows/app conflict detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Set, Tuple

# Canonical modifier ordering
MOD_ORDER = ("Ctrl", "Alt", "Shift", "Win")

MOD_ALIASES: Dict[str, str] = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "alt": "Alt",
    "menu": "Alt",
    "shift": "Shift",
    "win": "Win",
    "windows": "Win",
    "meta": "Win",
    "super": "Win",
}

# Known critical Windows / universal application shortcuts
SYSTEM_CONFLICTS: Dict[str, Tuple[str, str]] = {
    # combo: (severity: "critical"|"warning", explanation)
    "Ctrl+Alt+Delete": ("critical", "Reserved by Windows Security (SAS). Cannot be intercepted."),
    "Ctrl+Shift+Escape": ("critical", "Opens Windows Task Manager."),
    "Win+L": ("critical", "Locks Windows. Reserved by the OS."),
    "Alt+Tab": ("critical", "Windows application switcher."),
    "Alt+F4": ("critical", "Closes the active window."),
    "Win+D": ("warning", "Shows/hides the Windows desktop."),
    "Win+E": ("warning", "Opens Windows File Explorer."),
    "Win+R": ("warning", "Opens the Windows Run dialog."),
    "Win+S": ("warning", "Opens Windows Search."),
    "Win+V": ("warning", "Opens Windows Clipboard History."),
    "Win+Tab": ("warning", "Opens Windows Task View."),
    "Win+Space": ("warning", "Switches Windows keyboard input language."),
    "Win+H": ("warning", "Opens Windows built-in Voice Typing."),
    "Alt+Space": ("warning", "Opens the active window's system menu in many Windows apps."),
    "Ctrl+C": ("critical", "Standard Copy shortcut across all applications."),
    "Ctrl+V": ("critical", "Standard Paste shortcut across all applications."),
    "Ctrl+X": ("warning", "Standard Cut shortcut in editors and text fields. Consider adding Alt or Shift."),
    "Ctrl+Z": ("warning", "Standard Undo shortcut in most applications."),
    "Ctrl+Y": ("warning", "Standard Redo shortcut in most applications."),
    "Ctrl+A": ("warning", "Standard Select All shortcut."),
    "Ctrl+S": ("warning", "Standard Save shortcut in editors and Office apps."),
    "Ctrl+F": ("warning", "Standard Find shortcut in browsers, editors, and Office apps. Consider Ctrl+Alt+F."),
    "Ctrl+W": ("warning", "Closes current tab or document in browsers and editors."),
    "Ctrl+T": ("warning", "Opens a new tab in browsers."),
    "Ctrl+N": ("warning", "Opens a new window or document."),
    "Ctrl+P": ("warning", "Standard Print / Command Palette shortcut."),
    "Ctrl+Shift+P": ("warning", "Command Palette in VS Code and Antigravity IDE."),
    "F5": ("warning", "Refresh / Start Debugging in browsers and IDEs."),
}

# Win32 Virtual-Key mapping
KEY_NAME_TO_VK: Dict[str, int] = {
    "Space": 0x20,
    "Enter": 0x0D,
    "Tab": 0x09,
    "Escape": 0x1B,
    "Backspace": 0x08,
    "Delete": 0x2E,
    "Insert": 0x2D,
    "Home": 0x24,
    "End": 0x23,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "Up": 0x26,
    "Down": 0x28,
    "Left": 0x25,
    "Right": 0x27,
    "CapsLock": 0x14,
    "Pause": 0x13,
    "PrintScreen": 0x2C,
    "ScrollLock": 0x91,
    "Backtick": 0xC0,
    "`": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
}

for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    KEY_NAME_TO_VK[_ch] = ord(_ch)
for _d in "0123456789":
    KEY_NAME_TO_VK[_d] = ord(_d)
for _i in range(1, 25):
    KEY_NAME_TO_VK[f"F{_i}"] = 0x6F + _i

VK_TO_KEY_NAME: Dict[int, str] = {v: k for k, v in KEY_NAME_TO_VK.items()}
VK_TO_KEY_NAME[0xC0] = "Backtick"


@dataclass(frozen=True)
class ParsedShortcut:
    """Normalized representation of a keyboard shortcut."""

    modifiers: Tuple[str, ...]
    key: str
    vk: int
    display: str

    @property
    def has_ctrl(self) -> bool:
        return "Ctrl" in self.modifiers

    @property
    def has_alt(self) -> bool:
        return "Alt" in self.modifiers

    @property
    def has_shift(self) -> bool:
        return "Shift" in self.modifiers

    @property
    def has_win(self) -> bool:
        return "Win" in self.modifiers


@dataclass(frozen=True)
class ConflictInfo:
    """Describes a detected shortcut conflict."""

    severity: str  # "critical" | "warning" | "duplicate"
    combo: str
    message: str


def normalize_key_name(raw_key: str) -> str:
    k = raw_key.strip()
    if not k:
        return ""
    lower_map = {name.lower(): name for name in KEY_NAME_TO_VK}
    lower_map.update({
        "esc": "Escape",
        "return": "Enter",
        "del": "Delete",
        "ins": "Insert",
        "pgup": "PageUp",
        "pgdn": "PageDown",
        "grave": "Backtick",
        "comma": ",",
        "period": ".",
        "slash": "/",
        "semicolon": ";",
        "quote": "'",
        "minus": "-",
        "equal": "=",
        "plus": "=",
        "spacebar": "Space",
    })
    return lower_map.get(k.lower(), k.upper() if len(k) == 1 else k)


def parse_shortcut(combo: str) -> ParsedShortcut | None:
    """Parse a string like 'Ctrl+Alt+Space' into a ParsedShortcut or None."""
    if not combo or not combo.strip():
        return None
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    if not parts:
        return None

    mods: Set[str] = set()
    key = ""
    for part in parts:
        low = part.lower()
        if low in MOD_ALIASES:
            mods.add(MOD_ALIASES[low])
        else:
            key = normalize_key_name(part)

    if not key or key not in KEY_NAME_TO_VK:
        return None

    ordered_mods = tuple(m for m in MOD_ORDER if m in mods)
    display = "+".join([*ordered_mods, key])
    return ParsedShortcut(
        modifiers=ordered_mods,
        key=key,
        vk=KEY_NAME_TO_VK[key],
        display=display,
    )


def format_shortcut(modifiers: Set[str] | List[str] | Tuple[str, ...], key: str) -> str:
    """Format modifiers and key into canonical shortcut text."""
    norm_key = normalize_key_name(key)
    ordered = [m for m in MOD_ORDER if m in modifiers]
    return "+".join([*ordered, norm_key]) if norm_key else "+".join(ordered)


def detect_conflicts(
    combo: str,
    action: str,
    all_shortcuts: Dict[str, str],
) -> List[ConflictInfo]:
    """Detect OS reserved conflicts, common app conflicts, and duplicate assignments."""
    parsed = parse_shortcut(combo)
    if not parsed:
        return []

    conflicts: List[ConflictInfo] = []
    display = parsed.display

    if display in SYSTEM_CONFLICTS:
        sev, msg = SYSTEM_CONFLICTS[display]
        conflicts.append(ConflictInfo(severity=sev, combo=display, message=msg))
    elif not parsed.modifiers and parsed.key not in ("Escape", "Pause", "ScrollLock", "F13", "F14", "F15", "F16") and not parsed.key.startswith("F"):
        conflicts.append(
            ConflictInfo(
                severity="warning",
                combo=display,
                message=f"'{display}' has no modifier key and would interfere with normal typing.",
            )
        )

    for other_action, other_combo in all_shortcuts.items():
        if other_action == action or not other_combo:
            continue
        other_parsed = parse_shortcut(other_combo)
        if other_parsed and other_parsed.display == display:
            conflicts.append(
                ConflictInfo(
                    severity="duplicate",
                    combo=display,
                    message=f"Already assigned to '{other_action.replace('_', ' ')}'.",
                )
            )

    return conflicts

