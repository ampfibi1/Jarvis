"""Policy engine: the only component that decides whether a tool call may run.

Decisions depend solely on the tool name and its validated arguments. Any
"risk" or "requires_approval" hint from a caller or a model is ignored.
Unknown tools and errors fail closed (deny).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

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


def decide(tool: str, args: BaseModel) -> Decision:
    try:
        return _decide(tool, args)
    except Exception:  # fail closed
        return Decision(Verdict.DENY, Risk.HIGH, "policy.error", "policy evaluation failed")


def _decide(tool: str, args: BaseModel) -> Decision:
    base = _BASE_RULES.get(tool)
    if base is None:
        return Decision(Verdict.DENY, Risk.HIGH, "tool.unregistered", "tool is not allowed")
    verdict, risk = base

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
