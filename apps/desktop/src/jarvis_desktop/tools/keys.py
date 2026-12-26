"""Key vocabulary shared by the policy engine and the input adapters.

Only names in this module can ever reach an input adapter. Anything else is
rejected during validation, before policy is consulted.
"""

from __future__ import annotations

import string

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
