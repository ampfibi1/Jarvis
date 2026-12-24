"""Registry of the tools the agent can execute, with their handlers.

A tool exists only if it is registered here. Handlers run in a worker thread
and receive already-validated, policy-approved arguments.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel

from jarvis_desktop.orchestration.killswitch import KillSwitch
from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.security.apps import AppNotAllowedError, AppNotFoundError, AppResolver
from jarvis_desktop.tools.desktop import ActionAbortedError, DesktopAdapter, WindowInfo
from jarvis_desktop.tools.schemas import (
    AppArgs,
    CaptureScreenshotArgs,
    InputTargetArgs,
    KeyboardHotkeyArgs,
    KeyboardPressArgs,
    KeyboardTypeArgs,
    MouseClickArgs,
    MouseScrollArgs,
    NoArgs,
    OpenUrlArgs,
    PointArgs,
)


class ToolError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ToolContext:
    adapter: DesktopAdapter
    apps: AppResolver
    kill: KillSwitch
    screenshot_max_width: int = 1600
    launch_wait_s: float = 10.0
    poll_interval_s: float = 0.25


Handler = Callable[[ToolContext, Any], dict[str, Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Handler
    is_input: bool  # sends synthetic input -> subject to focus/elevation guards


def window_dict(w: WindowInfo) -> dict[str, Any]:
    d = asdict(w)
    d["rect"] = asdict(w.rect)
    d.pop("image_path", None)
    return d


# --- guards -----------------------------------------------------------------


def _check_point(ctx: ToolContext, x: int, y: int) -> None:
    vs = ctx.adapter.virtual_screen()
    if not vs.contains(x, y):
        raise ToolError(ErrorCode.OUT_OF_BOUNDS, "point is outside the virtual screen")
    if not any(m.contains(x, y) for m in ctx.adapter.monitors()):
        raise ToolError(ErrorCode.OUT_OF_BOUNDS, "point is not on any monitor")


def _check_input_target(ctx: ToolContext, args: InputTargetArgs) -> None:
    win = ctx.adapter.active_window()
    if win is None:
        # No foreground window (focus change in progress, secure desktop, lock
        # screen): we cannot tell where input would land, so refuse.
        raise ToolError(ErrorCode.FOCUS_MISMATCH, "no foreground window to receive input")
    if args.expected_process is not None and (
        win.process_name != args.expected_process.lower()
        or not ctx.apps.is_trusted_image(win.image_path)
    ):
        # Name alone is not enough: a same-named exe in Downloads would match.
        raise ToolError(
            ErrorCode.FOCUS_MISMATCH,
            f"the window in front is not a trusted {args.expected_process.lower()} window; "
            "open or focus that app first",
        )
    if win.is_elevated is not False:
        # Windows (UIPI) silently drops input to elevated windows; refuse up
        # front, and fail closed when elevation could not be determined.
        raise ToolError(
            ErrorCode.TARGET_ELEVATED, "foreground window is elevated or could not be verified"
        )


def _check_abort(ctx: ToolContext) -> None:
    if ctx.kill.tripped:
        raise ActionAbortedError("emergency stop is active")


# --- handlers ---------------------------------------------------------------


def capture_screenshot(ctx: ToolContext, args: CaptureScreenshotArgs) -> dict[str, Any]:
    if args.monitor > len(ctx.adapter.monitors()):
        raise ToolError(ErrorCode.INVALID_ARGS, "no such monitor")
    shot = ctx.adapter.capture(args.monitor, ctx.screenshot_max_width)
    # Returned in memory only; never written to disk by the agent.
    return {
        "mime": shot.mime,
        "image_base64": base64.b64encode(shot.data).decode("ascii"),
        "width": shot.width,
        "height": shot.height,
        "origin_x": shot.origin_x,
        "origin_y": shot.origin_y,
        "monitor": shot.monitor,
        "scale": shot.scale,
    }


def get_active_window(ctx: ToolContext, args: NoArgs) -> dict[str, Any]:
    win = ctx.adapter.active_window()
    return {"window": window_dict(win) if win else None}


def list_open_windows(ctx: ToolContext, args: NoArgs) -> dict[str, Any]:
    return {"windows": [window_dict(w) for w in ctx.adapter.list_windows()]}


def _app_windows(ctx: ToolContext, process_name: str) -> list[WindowInfo]:
    """Windows of an allowlisted app: same image name AND a trusted image path."""
    return [
        w
        for w in ctx.adapter.list_windows()
        if w.process_name == process_name and ctx.apps.is_trusted_image(w.image_path)
    ]


def _find_app_window(ctx: ToolContext, process_name: str) -> WindowInfo | None:
    wins = _app_windows(ctx, process_name)
    return wins[0] if wins else None


def _focus(ctx: ToolContext, win: WindowInfo) -> dict[str, Any]:
    if not ctx.adapter.focus_window(win.hwnd):
        raise ToolError(ErrorCode.FOCUS_FAILED, "Windows refused to bring the window to front")
    active = ctx.adapter.active_window()
    if active is None or active.hwnd != win.hwnd:
        raise ToolError(ErrorCode.FOCUS_FAILED, "window did not become the foreground window")
    return {"focused": window_dict(active)}


def _entry(ctx: ToolContext, app_id: str) -> Any:
    try:
        return ctx.apps.entry(app_id)
    except AppNotAllowedError:
        raise ToolError(ErrorCode.APP_NOT_ALLOWED, "app is not in the allowlist") from None


def open_application(ctx: ToolContext, args: AppArgs) -> dict[str, Any]:
    entry = _entry(ctx, args.app)
    try:
        exe = ctx.apps.resolve_executable(args.app)
    except AppNotFoundError:
        raise ToolError(ErrorCode.APP_NOT_FOUND, "allowlisted app is not installed") from None
    before = {w.hwnd for w in _app_windows(ctx, entry.process_name)}
    pid = ctx.adapter.launch(exe)
    deadline = time.monotonic() + ctx.launch_wait_s
    while True:
        _check_abort(ctx)
        wins = _app_windows(ctx, entry.process_name)
        new = [w for w in wins if w.hwnd not in before]
        target = new[0] if new else (wins[0] if wins else None)
        if target is not None:
            result = _focus(ctx, target)
            return {"app": args.app, "launched_pid": pid, "new_window": bool(new), **result}
        if time.monotonic() >= deadline:
            raise ToolError(ErrorCode.TOOL_TIMEOUT, "app started but no window appeared")
        time.sleep(ctx.poll_interval_s)


def open_url(ctx: ToolContext, args: OpenUrlArgs) -> dict[str, Any]:
    entry = _entry(ctx, args.app)
    if not entry.accepts_url:
        raise ToolError(ErrorCode.APP_NOT_ALLOWED, "app is not an allowlisted browser")
    if not args.url.startswith("https://"):  # defence in depth; validated already
        raise ToolError(ErrorCode.INVALID_ARGS, "only https URLs")
    try:
        exe = ctx.apps.resolve_executable(args.app)
    except AppNotFoundError:
        raise ToolError(ErrorCode.APP_NOT_FOUND, "allowlisted browser is not installed") from None
    pid = ctx.adapter.launch(exe, args.url)
    deadline = time.monotonic() + ctx.launch_wait_s
    while True:
        _check_abort(ctx)
        win = _find_app_window(ctx, entry.process_name)
        if win is not None:
            try:
                return {"app": args.app, "launched_pid": pid, **_focus(ctx, win)}
            except ToolError:
                return {"app": args.app, "launched_pid": pid, "focused": None}
        if time.monotonic() >= deadline:
            raise ToolError(ErrorCode.TOOL_TIMEOUT, "browser started but no window appeared")
        time.sleep(ctx.poll_interval_s)


def focus_window(ctx: ToolContext, args: AppArgs) -> dict[str, Any]:
    entry = _entry(ctx, args.app)
    win = _find_app_window(ctx, entry.process_name)
    if win is None:
        raise ToolError(
            ErrorCode.TOOL_FAILED,
            f"{args.app} has no open window; start it with open_application",
        )
    return {"app": args.app, **_focus(ctx, win)}


def mouse_move(ctx: ToolContext, args: PointArgs) -> dict[str, Any]:
    _check_point(ctx, args.x, args.y)
    ctx.adapter.mouse_move(args.x, args.y)
    return {"x": args.x, "y": args.y}


def mouse_click(ctx: ToolContext, args: MouseClickArgs) -> dict[str, Any]:
    _check_point(ctx, args.x, args.y)
    _check_input_target(ctx, args)
    ctx.adapter.mouse_click(args.x, args.y, args.button, args.count)
    return {"x": args.x, "y": args.y, "button": args.button, "count": args.count}


def mouse_scroll(ctx: ToolContext, args: MouseScrollArgs) -> dict[str, Any]:
    _check_point(ctx, args.x, args.y)
    _check_input_target(ctx, args)
    ctx.adapter.mouse_scroll(args.x, args.y, args.notches)
    return {"x": args.x, "y": args.y, "notches": args.notches}


def keyboard_type(ctx: ToolContext, args: KeyboardTypeArgs) -> dict[str, Any]:
    _check_input_target(ctx, args)
    ctx.adapter.type_text(args.text)
    return {"typed_chars": len(args.text)}


def keyboard_press(ctx: ToolContext, args: KeyboardPressArgs) -> dict[str, Any]:
    _check_input_target(ctx, args)
    ctx.adapter.press_keys([args.key])
    return {"keys": [args.key]}


def keyboard_hotkey(ctx: ToolContext, args: KeyboardHotkeyArgs) -> dict[str, Any]:
    _check_input_target(ctx, args)
    ctx.adapter.press_keys(args.keys)
    return {"keys": list(args.keys)}


TOOLS: dict[str, ToolSpec] = {
    s.name: s
    for s in (
        ToolSpec(
            "capture_screenshot",
            "Capture the screen (0 = all monitors).",
            CaptureScreenshotArgs,
            capture_screenshot,
            False,
        ),
        ToolSpec(
            "get_active_window", "Describe the foreground window.", NoArgs, get_active_window, False
        ),
        ToolSpec(
            "list_open_windows", "List visible top-level windows.", NoArgs, list_open_windows, False
        ),
        ToolSpec(
            "open_application",
            "Start an allowlisted app and focus its window.",
            AppArgs,
            open_application,
            False,
        ),
        ToolSpec(
            "open_url",
            "Open an https URL in an allowlisted browser (e.g. a search results page).",
            OpenUrlArgs,
            open_url,
            False,
        ),
        ToolSpec(
            "focus_window",
            "Bring an allowlisted app's window to the front.",
            AppArgs,
            focus_window,
            False,
        ),
        ToolSpec(
            "mouse_move", "Move the cursor to screen coordinates.", PointArgs, mouse_move, True
        ),
        ToolSpec("mouse_click", "Click at screen coordinates.", MouseClickArgs, mouse_click, True),
        ToolSpec(
            "mouse_scroll",
            "Scroll the wheel at screen coordinates.",
            MouseScrollArgs,
            mouse_scroll,
            True,
        ),
        ToolSpec(
            "keyboard_type",
            "Type Unicode text (no newlines).",
            KeyboardTypeArgs,
            keyboard_type,
            True,
        ),
        ToolSpec(
            "keyboard_press",
            "Press a single allowlisted key.",
            KeyboardPressArgs,
            keyboard_press,
            True,
        ),
        ToolSpec(
            "keyboard_hotkey",
            "Press an allowlisted key combination.",
            KeyboardHotkeyArgs,
            keyboard_hotkey,
            True,
        ),
    )
}
