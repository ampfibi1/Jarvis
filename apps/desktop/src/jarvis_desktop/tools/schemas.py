"""Typed argument models for every registered tool.

All models forbid extra fields and use strict types, so a caller (and later the
model planner) cannot smuggle extra parameters or rely on type coercion.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from jarvis_desktop.tools.keys import KNOWN_KEYS, MODIFIERS, normalize_key

MAX_TYPE_CHARS = 500
APP_ID_PATTERN = r"^[a-z][a-z0-9_-]{0,31}$"
# "chrome.exe" on Windows, "chrome" on Linux.
PROCESS_NAME_PATTERN = r"^[A-Za-z0-9_.+-]{1,64}$"

Coord = Annotated[int, Field(ge=-32768, le=32767)]


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class InputTargetArgs(ToolArgs):
    # Optional guard: if set, the foreground window must belong to this
    # process (e.g. "notepad.exe") or the action is refused.
    expected_process: Annotated[str, Field(pattern=PROCESS_NAME_PATTERN)] | None = None


class NoArgs(ToolArgs):
    pass


class CaptureScreenshotArgs(ToolArgs):
    monitor: Annotated[int, Field(ge=0, le=16)] = 0  # 0 = whole virtual screen


class AppArgs(ToolArgs):
    app: Annotated[str, Field(pattern=APP_ID_PATTERN)]


class SwitchWindowArgs(ToolArgs):
    title: Annotated[str, Field(min_length=2, max_length=200)]  # any part of the title


class ClickElementArgs(InputTargetArgs):
    element: Annotated[int, Field(ge=1, le=1000)]  # number from ui_elements
    button: Literal["left", "right"] = "left"
    count: Annotated[int, Field(ge=1, le=2)] = 1


class ClickSequenceArgs(InputTargetArgs):
    # Several controls of one window, pressed in this order.
    elements: Annotated[
        list[Annotated[int, Field(ge=1, le=1000)]], Field(min_length=2, max_length=20)
    ]


class RememberArgs(ToolArgs):
    fact: Annotated[str, Field(min_length=3, max_length=300)]


class ForgetArgs(ToolArgs):
    memory_id: Annotated[int, Field(ge=1)]


class SaveRoutineArgs(ToolArgs):
    name: Annotated[str, Field(min_length=2, max_length=60)]


class ReadWindowArgs(ToolArgs):
    start: Annotated[int, Field(ge=0, le=1_000_000)] = 0  # continue a long text here


class LookCloserArgs(ToolArgs):
    # Top left corner and size, in screen coordinates like mouse_click.
    x: Coord
    y: Coord
    width: Annotated[int, Field(ge=40, le=900)]
    height: Annotated[int, Field(ge=40, le=700)]


class OpenUrlArgs(ToolArgs):
    app: Annotated[str, Field(pattern=APP_ID_PATTERN)]  # an allowlisted browser
    url: Annotated[str, Field(min_length=9, max_length=2048)]

    @field_validator("url")
    @classmethod
    def _safe_url(cls, v: str) -> str:
        # https only; no whitespace/control chars (which could become extra
        # command-line arguments or browser flags); no user:pass@ tricks.
        if any(ch.isspace() or unicodedata.category(ch) == "Cc" for ch in v):
            raise ValueError("url contains whitespace or control characters")
        parts = urlsplit(v)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("only https:// URLs with a host are allowed")
        if parts.username or parts.password or "@" in parts.netloc:
            raise ValueError("credentials in URLs are not allowed")
        return v


class OpenWebsiteArgs(ToolArgs):
    site: Annotated[str, Field(pattern=APP_ID_PATTERN)]  # a name of orchestration/sites.json
    search: Annotated[str, Field(min_length=1, max_length=200)] | None = None  # words to look for


class PointArgs(InputTargetArgs):
    x: Coord
    y: Coord


class MouseClickArgs(PointArgs):
    button: Literal["left", "right", "middle"] = "left"
    count: Annotated[int, Field(ge=1, le=2)] = 1


class MouseScrollArgs(PointArgs):
    notches: Annotated[int, Field(ge=-20, le=20)]

    @field_validator("notches")
    @classmethod
    def _non_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("notches must be non-zero")
        return v


class KeyboardTypeArgs(InputTargetArgs):
    text: Annotated[str, Field(min_length=1, max_length=MAX_TYPE_CHARS)]

    @field_validator("text")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        # Newlines would act as Enter (a submit); other control characters
        # can trigger shortcuts. Tab is allowed. Bangla / any printable
        # Unicode (incl. ZWJ/ZWNJ used in Bangla conjuncts) is fine.
        for ch in v:
            if ch == "\t":
                continue
            cat = unicodedata.category(ch)
            if cat in ("Cc", "Zl", "Zp"):
                raise ValueError("text contains a control or line-break character")
        return v


class TypeIntoArgs(KeyboardTypeArgs):
    element: Annotated[int, Field(ge=1, le=1000)]  # a text box from ui_elements
    replace: bool = False


class KeyboardPressArgs(InputTargetArgs):
    key: str

    @field_validator("key")
    @classmethod
    def _known(cls, v: str) -> str:
        key = normalize_key(v)
        if key not in KNOWN_KEYS or key in MODIFIERS - {"win"}:
            raise ValueError("unknown or unsupported key")
        return key


class KeyboardHotkeyArgs(InputTargetArgs):
    keys: Annotated[list[str], Field(min_length=2, max_length=4)]

    @field_validator("keys")
    @classmethod
    def _shape(cls, v: list[str]) -> list[str]:
        keys = [normalize_key(k) for k in v]
        if any(k not in KNOWN_KEYS for k in keys):
            raise ValueError("unknown or unsupported key")
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate key")
        *mods, main = keys
        if not mods or any(m not in MODIFIERS for m in mods) or main in MODIFIERS:
            raise ValueError("hotkey must be modifier(s) followed by one non-modifier key")
        # Canonical order so policy matching is order-independent for modifiers.
        return [*sorted(mods), main]
