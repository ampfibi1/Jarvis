"""Key vocabulary shared by the policy engine and the input adapters.

Only names in this module can ever reach an input adapter. Anything else is
rejected during validation, before policy is consulted.
"""

from __future__ import annotations

import string
import sys
from collections.abc import Sequence

# They work in any program.
_BOTH = "Control+Option" if sys.platform == "darwin" else "Ctrl+Alt"
STOP_HOTKEY_LABEL = f"{_BOTH}+Shift+S"
TALK_HOTKEY_LABEL = f"{_BOTH}+J"

MODIFIERS: frozenset[str] = frozenset({"ctrl", "shift", "alt", "win"})

# Windows virtual-key codes.
VK_CODES: dict[str, int] = {
    **{c: ord(c.upper()) for c in string.ascii_lowercase},
    **{d: ord(d) for d in string.digits},
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "space": 0x20,
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "insert": 0x2D,
    "printscreen": 0x2C,
    "plus": 0xBB,
    "minus": 0xBD,
    "volumemute": 0xAD,
    "volumedown": 0xAE,
    "volumeup": 0xAF,
    "playpause": 0xB3,
}

# Only for a person in manual control, never for the AI (see security/policy.py): the
# Windows key opens the Run dialog, Settings and more.
HAND_ONLY_KEYS: frozenset[str] = frozenset(
    {
        "win",
        "insert",
        "printscreen",
        "plus",
        "minus",
        "volumemute",
        "volumedown",
        "volumeup",
        "playpause",
    }
)

# Keys that need KEYEVENTF_EXTENDEDKEY when sent with SendInput.
EXTENDED_KEYS: frozenset[str] = frozenset(
    {
        "delete",
        "home",
        "end",
        "pageup",
        "pagedown",
        "left",
        "up",
        "right",
        "down",
        "insert",
        "printscreen",
        "win",
        "volumemute",
        "volumedown",
        "volumeup",
        "playpause",
    }
)

KNOWN_KEYS: frozenset[str] = frozenset(VK_CODES)

# The same keys for Linux: X11 calls them by "keysyms". Letters, digits and Latin signs
# have the number of their character.
KEYSYMS: dict[str, int] = {
    **{c: ord(c) for c in string.ascii_lowercase + string.digits},
    **{f"f{i}": 0xFFBD + i for i in range(1, 13)},
    "enter": 0xFF0D,
    "tab": 0xFF09,
    "esc": 0xFF1B,
    "backspace": 0xFF08,
    "delete": 0xFFFF,
    "home": 0xFF50,
    "left": 0xFF51,
    "up": 0xFF52,
    "right": 0xFF53,
    "down": 0xFF54,
    "pageup": 0xFF55,
    "pagedown": 0xFF56,
    "end": 0xFF57,
    "space": 0x20,
    "ctrl": 0xFFE3,
    "shift": 0xFFE1,
    "alt": 0xFFE9,
    "win": 0xFFEB,
    "insert": 0xFF63,
    "printscreen": 0xFF61,
    "plus": ord("="),  # the key, as on Windows: it makes "=" without Shift
    "minus": ord("-"),
    "volumemute": 0x1008FF12,
    "volumedown": 0x1008FF11,
    "volumeup": 0x1008FF13,
    "playpause": 0x1008FF14,
}

# The same keys for a Mac: the number of the place on the keyboard.
MAC_KEYS: dict[str, int] = {
    **dict(zip("asdfhgzxcv", range(10), strict=True)),
    **dict(zip("bqweryt123465", range(11, 24), strict=True)),
    **{"9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37},
    **{"j": 38, "k": 40, "n": 45, "m": 46, "plus": 24, "minus": 27},
    **{"f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100},
    **{"f9": 101, "f10": 109, "f11": 103, "f12": 111},
    **{"enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53, "insert": 114},
    **{"home": 115, "pageup": 116, "delete": 117, "end": 119, "pagedown": 121},
    **{"left": 123, "right": 124, "down": 125, "up": 126},
    **{"command": 55, "shift": 56, "option": 58, "control": 59},
}
MAC_FLAGS = {"shift": 1 << 17, "control": 1 << 18, "option": 1 << 19, "command": 1 << 20}
MAC_MEDIA = {"volumeup": 0, "volumedown": 1, "volumemute": 7, "playpause": 16}

# "ctrl" stands for the key that shortcuts begin with, and that is Command on a Mac.
_MAC_MODIFIERS = {"ctrl": "command", "alt": "option", "shift": "shift", "win": "control"}
_MAC_SPECIAL: dict[tuple[str, ...], tuple[tuple[str, ...], str]] = {
    ("win",): (("command",), "space"),  # where one opens apps, like the Start menu
    ("printscreen",): (("command", "shift"), "3"),
    ("ctrl", "y"): (("command", "shift"), "z"),
    ("alt", "f4"): (("command",), "w"),
    ("alt", "tab"): (("command",), "tab"),
    ("alt", "shift", "tab"): (("command", "shift"), "tab"),
    ("ctrl", "tab"): (("control",), "tab"),
    ("ctrl", "shift", "tab"): (("control", "shift"), "tab"),
    ("win", "tab"): (("control",), "up"),  # all windows at once
    ("ctrl", "left"): (("option",), "left"),  # one word
    ("ctrl", "right"): (("option",), "right"),
    ("ctrl", "backspace"): (("option",), "backspace"),
}


def mac_combo(keys: Sequence[str]) -> tuple[tuple[str, ...], str]:
    """What to hold and what to press on a Mac for these keys of a Windows keyboard."""
    *mods, main = keys
    if found := _MAC_SPECIAL.get((*sorted(mods), main)):
        return found
    return tuple(_MAC_MODIFIERS[m] for m in mods), main


def keysym_of(char: str) -> int:
    """The keysym that types this character."""
    if char == "\n":
        return KEYSYMS["enter"]
    if char == "\t":
        return KEYSYMS["tab"]
    code = ord(char)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 | code


_ALIASES = {
    "control": "ctrl",
    "escape": "esc",
    "return": "enter",
    "del": "delete",
    "windows": "win",
    "ins": "insert",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "arrowleft": "left",
    "arrowright": "right",
    "arrowup": "up",
    "arrowdown": "down",
}


def normalize_key(name: str) -> str:
    """Lower-case a key name and resolve common aliases. Does not validate."""
    key = name.strip().lower()
    return _ALIASES.get(key, key)
