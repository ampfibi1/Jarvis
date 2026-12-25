"""Turning finished steps into a routine, and a routine back into tool calls.

Numbers of controls and places on the screen change from one day to the next, so
a click is kept as "the button Send in chrome.exe", never as a number or a
position. A step that has no such lasting description is kept as "ask the AI":
when a routine gets there, or finds the screen different, the model takes over.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from jarvis_desktop.orchestration.instant import normalize
from jarvis_desktop.tools.desktop import UiElement, WindowInfo
from jarvis_desktop.tools.registry import ToolContext, seen_element
from jarvis_desktop.tools.schemas import PROCESS_NAME_PATTERN

ASK_AI = "ask_ai"
HIDDEN = "(password, hidden)"  # what uia.py shows instead of a password

# Looking and remembering change nothing on the screen: nothing to repeat.
_NOT_REPEATED = frozenset(
    {
        "capture_screenshot",
        "get_active_window",
        "list_open_windows",
        "look_closer",
        "read_window",
        "mouse_move",
        "remember",
        "forget",
        "save_routine",
    }
)
_RUN = re.compile(
    r"(?:please )?(?:run|start|do) (?:my |the )?(.+?)(?: routine| workflow)?(?: please)?"
)


def record(
    ctx: ToolContext, tool: str, args: dict[str, Any], description: str, say: str
) -> dict[str, Any] | None:
    """One step that has just worked, described so that it can be found again."""
    if tool in _NOT_REPEATED:
        return None
    step: dict[str, Any] = {"tool": tool, "args": args, "description": description, "say": say}
    ask = {"tool": ASK_AI, "args": {}, "description": description, "say": say}
    if tool == "mouse_click":
        return ask
    if tool in ("click_element", "type_into", "click_sequence"):
        refs = args["elements"] if tool == "click_sequence" else [args["element"]]
        targets = [seen_element(ctx, int(r)) for r in refs]
        kept = [t for t in targets if t is not None and _recognisable(ctx, t)]
        if len(kept) != len(refs) or any(t.value == HIDDEN for t in kept):
            return ask  # also: a password is never stored
        step["targets"] = [
            {"role": t.role, "name": t.name, "automation_id": t.automation_id} for t in kept
        ]
        step["args"] = {k: v for k, v in args.items() if k not in ("element", "elements")}
    if tool == "keyboard_type" and ctx.seen and any(e.value == HIDDEN for e in ctx.seen[1]):
        return ask  # this may be the password
    if tool == "mouse_scroll":
        step["args"] = {k: v for k, v in args.items() if k not in ("x", "y")}
    return step


def _recognisable(ctx: ToolContext, target: UiElement) -> bool:
    """Whether its name alone leads back to this control."""
    seen = ctx.seen[1] if ctx.seen else []
    return bool(target.name or target.automation_id) and (
        sum(e.same_control(target) for e in seen) == 1
    )


def in_window(step: dict[str, Any], window: WindowInfo | None) -> dict[str, Any]:
    """Tie a step that types or clicks to the program it was done in."""
    process = window.process_name if window else ""
    if step["tool"] == ASK_AI or not re.fullmatch(PROCESS_NAME_PATTERN, process):
        return step
    return {**step, "args": {"expected_process": process, **step["args"]}}


def ready_args(ctx: ToolContext, step: dict[str, Any]) -> dict[str, Any] | None:
    """The arguments for this step on the screen of now; None if it does not fit (yet)."""
    window = ctx.adapter.active_window()
    args = dict(step["args"])
    wanted = args.get("expected_process")
    if wanted and (window is None or window.process_name != wanted.lower()):
        return None
    if step["tool"] == "mouse_scroll":
        if window is None:
            return None
        r = window.rect
        return {**args, "x": (r.left + r.right) // 2, "y": (r.top + r.bottom) // 2}
    targets = step.get("targets")
    if not targets:
        return args
    if window is None:
        return None
    elements = ctx.adapter.ui_elements(window.hwnd)
    refs = []
    for t in targets:
        hits = [
            e
            for e in elements
            if e.enabled
            and (e.role, e.name, e.automation_id) == (t["role"], t["name"], t["automation_id"])
        ]
        if len(hits) != 1:
            return None
        refs.append(hits[0].ref)
    ctx.seen = (window.hwnd, elements)  # the click is checked against this
    if step["tool"] == "click_sequence":
        return {**args, "elements": refs}
    return {**args, "element": refs[0]}


def named_in(request: str, names: Iterable[str]) -> str | None:
    """The routine this whole request asks for: its name, or "run <name>"."""
    said = normalize(request)
    by_name = {normalize(n): n for n in names}
    if said in by_name:
        return by_name[said]
    m = _RUN.fullmatch(said)
    return by_name.get(m[1]) if m else None
