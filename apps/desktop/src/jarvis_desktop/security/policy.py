"""Policy engine: the only component that decides whether a tool call may run.

Decisions depend solely on the tool name and its validated arguments. Any
"risk" or "requires_approval" hint from a caller or a model is ignored.
Unknown tools and errors fail closed (deny).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from jarvis_desktop.tools.keys import HAND_ONLY_KEYS
from jarvis_desktop.tools.schemas import KeyboardHotkeyArgs, KeyboardPressArgs


class Verdict(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


class Risk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    risk: Risk
    rule_id: str
    reason: str


_BASE_RULES: dict[str, tuple[Verdict, Risk]] = {
    "capture_screenshot": (Verdict.ALLOW, Risk.LOW),
    "get_active_window": (Verdict.ALLOW, Risk.LOW),
    "list_open_windows": (Verdict.ALLOW, Risk.LOW),
    "open_application": (Verdict.ALLOW, Risk.LOW),  # allowlist enforced by resolver
    "focus_window": (Verdict.ALLOW, Risk.LOW),  # allowlist enforced by resolver
    "switch_window": (Verdict.ALLOW, Risk.LOW),  # only windows that are already open
    "click_element": (Verdict.ALLOW, Risk.MEDIUM),
    "click_sequence": (Verdict.ALLOW, Risk.MEDIUM),
    "type_into": (Verdict.ALLOW, Risk.MEDIUM),
    # A page could tell the model to "remember" something: a person decides.
    "remember": (Verdict.REQUIRE_APPROVAL, Risk.MEDIUM),
    "forget": (Verdict.REQUIRE_APPROVAL, Risk.LOW),
    # It will act again later, with one word: a person decides.
    "save_routine": (Verdict.REQUIRE_APPROVAL, Risk.MEDIUM),
    "read_window": (Verdict.ALLOW, Risk.LOW),
    "look_closer": (Verdict.ALLOW, Risk.LOW),
    "open_url": (Verdict.ALLOW, Risk.MEDIUM),  # https only, allowlisted browsers only
    "open_website": (Verdict.ALLOW, Risk.LOW),  # fixed addresses only (sites.json)
    "mouse_move": (Verdict.ALLOW, Risk.LOW),
    "mouse_scroll": (Verdict.ALLOW, Risk.LOW),
    "mouse_click": (Verdict.ALLOW, Risk.MEDIUM),
    "keyboard_type": (Verdict.ALLOW, Risk.MEDIUM),
    "keyboard_press": (Verdict.ALLOW, Risk.MEDIUM),
    "keyboard_hotkey": (Verdict.ALLOW, Risk.MEDIUM),
}

# Single keys whose effect is "submit / send".
_APPROVAL_KEYS = frozenset({"enter"})

# Hotkeys (modifiers sorted alphabetically, then the key).
_ALLOWED_HOTKEYS = frozenset(
    {
        ("ctrl", "c"),
        ("ctrl", "v"),
        ("ctrl", "x"),
        ("ctrl", "a"),
        ("ctrl", "z"),
        ("ctrl", "y"),
        ("ctrl", "f"),
        ("ctrl", "t"),
        ("ctrl", "l"),
        ("ctrl", "tab"),
        ("ctrl", "shift", "tab"),
        ("shift", "tab"),
    }
)
_APPROVAL_HOTKEYS = frozenset(
    {
        ("alt", "f4"),  # closes the window
        ("ctrl", "w"),  # closes tab/window
        ("ctrl", "shift", "w"),
        ("ctrl", "s"),  # may overwrite a file
        ("ctrl", "enter"),  # submit in many chat apps
    }
)


# Locking the PC would also lock out the phone: Windows shows and takes nothing then.
_LOCKS_OUT = ("win", "l")
# With Ctrl+Alt on Linux: another text screen, or the end of the session.
_LEAVES_RE = re.compile(r"f\d+|backspace|delete")


# With full access the AI may also arrange the windows. Never Run (Win+R), the quick menu
# (Win+X) or the Start menu: from there every program and command starts.
_FULL_ACCESS_WIN = frozenset({"m", "d", "e", "tab", "up", "down", "left", "right", "home"})
_NEVER_FOR_AI = frozenset({("ctrl", "esc"), ("ctrl", "shift", "esc"), ("alt", "ctrl", "delete")})
# Linux desktops open a command line, a box for commands or their menu with these, end the
# session, or switch to a text screen that neither JARVIS nor the phone can leave.
_LINUX = sys.platform == "linux"
_MAC = sys.platform == "darwin"
# With "ctrl" for Command: lock the screen, and end the session with or without a question.
_LEAVES_MAC = {("ctrl", "win", "q"), ("ctrl", "shift", "q"), ("alt", "ctrl", "shift", "q")}
# Spotlight and the search of the Finder open anything, and "Force Quit" ends anything.
_MAC_NEVER_FOR_AI = frozenset({("ctrl", "space"), ("alt", "ctrl", "space"), ("alt", "ctrl", "esc")})
_LINUX_NEVER_FOR_AI = frozenset({("alt", "f1"), ("alt", "f2"), ("alt", "f3")})
_SOUND_KEYS = frozenset({"volumemute", "volumedown", "volumeup", "playpause"})


def decide(
    tool: str, args: BaseModel, *, by_hand: bool = False, full_access: bool = False
) -> Decision:
    """``by_hand``: a person in manual control presses this key themselves, so it may be
    any key. They could click the same thing with the mouse anyway.

    ``full_access``: the user switched it on, on the PC. It widens the keys of the AI; that
    nobody is asked is decided where the asking is done (orchestration/tasks.py)."""
    try:
        if full_access and (
            (isinstance(args, KeyboardHotkeyArgs) and _arranges(args.keys))
            or (isinstance(args, KeyboardPressArgs) and args.key in _SOUND_KEYS)
        ):
            return Decision(Verdict.ALLOW, Risk.MEDIUM, "hotkey.full_access", "full access is on")
        return _decide(tool, args, by_hand)
    except Exception:  # fail closed
        return Decision(Verdict.DENY, Risk.HIGH, "policy.error", "policy evaluation failed")


def _arranges(keys: list[str]) -> bool:
    *mods, main = keys
    if "win" in mods:
        return main in _FULL_ACCESS_WIN and set(mods) <= {"win", "shift"}
    combo = tuple(keys)
    if _LINUX and ({"alt", "ctrl"} <= set(mods) or combo in _LINUX_NEVER_FOR_AI):
        return False
    if _MAC and (combo in _MAC_NEVER_FOR_AI or combo in _LEAVES_MAC):
        return False
    return combo not in _NEVER_FOR_AI and combo not in _APPROVAL_HOTKEYS


def _decide(tool: str, args: BaseModel, by_hand: bool) -> Decision:
    base = _BASE_RULES.get(tool)
    if base is None:
        return Decision(Verdict.DENY, Risk.HIGH, "tool.unregistered", "tool is not allowed")
    verdict, risk = base

    if by_hand and isinstance(args, KeyboardHotkeyArgs):
        *mods, main = args.keys
        leaves: object = _LINUX and {"alt", "ctrl"} <= set(mods) and _LEAVES_RE.fullmatch(main)
        leaves = leaves or (_MAC and tuple(args.keys) in _LEAVES_MAC)
        if tuple(args.keys) == _LOCKS_OUT or leaves:
            return Decision(
                Verdict.DENY, Risk.HIGH, "hotkey.locks_out", "the phone could not unlock the PC"
            )
        return Decision(verdict, risk, "hotkey.by_hand", "pressed by a person in control")

    pressed: list[str] = []
    if isinstance(args, KeyboardPressArgs):
        pressed = [args.key]
    elif isinstance(args, KeyboardHotkeyArgs):
        pressed = args.keys
    if not by_hand and not HAND_ONLY_KEYS.isdisjoint(pressed):
        return Decision(Verdict.DENY, Risk.HIGH, "key.hand_only", "key not allowed")

    if isinstance(args, KeyboardPressArgs) and args.key in _APPROVAL_KEYS:
        return Decision(
            Verdict.REQUIRE_APPROVAL, Risk.HIGH, "key.submit", "Enter may submit or send"
        )

    if isinstance(args, KeyboardHotkeyArgs):
        combo = tuple(args.keys)
        if combo in _APPROVAL_HOTKEYS:
            return Decision(
                Verdict.REQUIRE_APPROVAL,
                Risk.HIGH,
                "hotkey.approval",
                "hotkey can close, save or submit",
            )
        if combo not in _ALLOWED_HOTKEYS:
            return Decision(Verdict.DENY, Risk.HIGH, "hotkey.not_allowlisted", "hotkey not allowed")

    return Decision(verdict, risk, f"tool.{tool}", "allowed by default policy")
