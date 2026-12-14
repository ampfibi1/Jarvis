"""Key vocabulary shared by the policy engine and the input adapters.

Only names in this module can ever reach an input adapter. Anything else is
rejected during validation, before policy is consulted.
"""

from __future__ import annotations

import string

MODIFIERS: frozenset[str] = frozenset({"ctrl", "shift", "alt"})

# Windows virtual-key codes. The Windows key is deliberately absent: it opens
# the Run dialog, Settings, lock screen, etc. and is never allowed in Phase 1.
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
}

# Keys that need KEYEVENTF_EXTENDEDKEY when sent with SendInput.
EXTENDED_KEYS: frozenset[str] = frozenset(
    {"delete", "home", "end", "pageup", "pagedown", "left", "up", "right", "down"}
)

KNOWN_KEYS: frozenset[str] = frozenset(VK_CODES)

_ALIASES = {
    "control": "ctrl",
    "escape": "esc",
    "return": "enter",
    "del": "delete",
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
