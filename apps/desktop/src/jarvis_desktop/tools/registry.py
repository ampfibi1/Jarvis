"""Registry of the tools the agent can execute, with their handlers.

A tool exists only if it is registered here. Handlers run in a worker thread
and receive already-validated, policy-approved arguments.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from pydantic import BaseModel

from jarvis_desktop.orchestration.killswitch import KillSwitch
from jarvis_desktop.orchestration.sites import all_sites
from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.security.apps import (
    BROWSER_PROCESSES,
    AppNotAllowedError,
    AppNotFoundError,
    AppResolver,
)
from jarvis_desktop.security.catalog import InstalledApp
from jarvis_desktop.security.scope import Scope, scope_of
from jarvis_desktop.storage.memory import MemoryFullError, MemoryStore
from jarvis_desktop.storage.routines import RoutineError, RoutineStore
from jarvis_desktop.tools.desktop import (
    ActionAbortedError,
    DesktopAdapter,
    Rect,
    UiElement,
    WindowInfo,
)
from jarvis_desktop.tools.schemas import (
    AppArgs,
    CaptureScreenshotArgs,
    ClickElementArgs,
    ClickSequenceArgs,
    ForgetArgs,
    InputTargetArgs,
    KeyboardHotkeyArgs,
    KeyboardPressArgs,
    KeyboardTypeArgs,
    LookCloserArgs,
    MouseClickArgs,
    MouseScrollArgs,
    NoArgs,
    OpenUrlArgs,
    OpenWebsiteArgs,
    PointArgs,
    ReadWindowArgs,
    RememberArgs,
    SaveRoutineArgs,
    SwitchWindowArgs,
    TypeIntoArgs,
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
    site_wait_s: float = 3.0
    typed_wait_s: float = 1.0  # until typed text is in its box, on a slow PC
    poll_interval_s: float = 0.25
    click_gap_s: float = 0.1
    # Start-menu apps beyond the allowlist, by id (see security/catalog.py).
    catalog: dict[str, InstalledApp] = field(default_factory=dict)
    # What people call these apps, as the connected AI says (orchestration/app_names.py).
    app_names: dict[str, tuple[str, ...]] = field(default_factory=dict)
    memory: MemoryStore | None = None
    routines: RoutineStore | None = None
    # The last finished task that can become a routine: (request, its steps).
    finished: tuple[str, list[dict[str, Any]]] | None = None
    # Text on the screen may be read and enlarged for the model (a setting).
    may_read_screen: bool = True
    # The part of the screen the model wants enlarged in its next picture.
    closeup: Rect | None = None
    # The app or website the running action was allowed for (None: this exact action).
    within: Scope | None = None
    # What the model was last shown: (window handle, its controls).
    seen: tuple[int, list[UiElement]] | None = None

    def app_from_catalog(self, app_id: str) -> InstalledApp | None:
        """The Start-menu app for this id, unless the allowlist can start it."""
        return None if app_id in self.apps.installed_ids() else self.catalog.get(app_id)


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
        # For a built-in app the name alone is not enough: a same-named exe in
        # Downloads would match. Other apps may be installed anywhere.
        or (
            win.process_name in ctx.apps.allowed_process_names()
            and not ctx.apps.is_trusted_image(win.image_path)
        )
    ):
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
    if ctx.within is not None and scope_of(ctx.adapter, win) != ctx.within:
        raise ToolError(
            ErrorCode.FOCUS_MISMATCH,
            f"{ctx.within.name} is not in front any more; look again",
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
        raise ToolError(ErrorCode.FOCUS_FAILED, "the window did not come to the front")
    active = ctx.adapter.active_window()
    if active is None or active.hwnd != win.hwnd:
        raise ToolError(ErrorCode.FOCUS_FAILED, "window did not become the foreground window")
    return {"focused": window_dict(active)}


def _entry(ctx: ToolContext, app_id: str) -> Any:
    try:
        return ctx.apps.entry(app_id)
    except AppNotAllowedError:
        raise ToolError(ErrorCode.APP_NOT_ALLOWED, "app is not in the allowlist") from None


NEW_WINDOW_WAIT_S = 1.5


def _is_of(window: WindowInfo, app: InstalledApp) -> bool:
    """Told by the path, on a Mac: an app is a folder there, with its program inside."""
    return app.launch_id.endswith(".app") and (window.image_path or "").startswith(
        app.launch_id + "/"
    )


def _open_from_catalog(ctx: ToolContext, app: InstalledApp) -> dict[str, Any]:
    before = {w.hwnd for w in ctx.adapter.list_windows()}
    fg = ctx.adapter.active_window()
    ctx.adapter.launch_app(app.launch_id)
    deadline = time.monotonic() + ctx.launch_wait_s
    reuse = min(deadline, time.monotonic() + NEW_WINDOW_WAIT_S)
    while time.monotonic() < deadline:
        _check_abort(ctx)
        new = [w for w in ctx.adapter.list_windows() if w.hwnd not in before]
        if new:
            return {"app": app.app_id, "new_window": True, **_focus(ctx, new[0])}
        active = ctx.adapter.active_window()
        there = active is not None and time.monotonic() >= reuse and _is_of(active, app)
        if active is not None and (there or fg is None or active.hwnd != fg.hwnd):
            # Already running: its window came to the front, or was there all the time.
            return {"app": app.app_id, "new_window": False, "focused": window_dict(active)}
        time.sleep(ctx.poll_interval_s)
    return {"app": app.app_id, "new_window": False, "note": "started, but no new window appeared"}


def open_application(ctx: ToolContext, args: AppArgs) -> dict[str, Any]:
    installed = ctx.app_from_catalog(args.app)
    if installed is not None:
        return _open_from_catalog(ctx, installed)
    entry = _entry(ctx, args.app)
    try:
        exe = ctx.apps.resolve_executable(args.app)
    except AppNotFoundError:
        raise ToolError(ErrorCode.APP_NOT_FOUND, "allowlisted app is not installed") from None
    before = {w.hwnd for w in _app_windows(ctx, entry.process_name)}
    fg = ctx.adapter.active_window()
    pid = ctx.adapter.launch(exe)
    deadline = time.monotonic() + ctx.launch_wait_s
    # A window that was open already may hold something else: give the new one time.
    # Some apps have only one, and bring it to the front.
    reuse = min(deadline, time.monotonic() + NEW_WINDOW_WAIT_S)
    while True:
        _check_abort(ctx)
        wins = _app_windows(ctx, entry.process_name)
        new = [w for w in wins if w.hwnd not in before]
        target = new[0] if new else None
        if target is None and wins:
            active = ctx.adapter.active_window()
            came = active is not None and (fg is None or active.hwnd != fg.hwnd)
            target = next((w for w in wins if came and active and w.hwnd == active.hwnd), None)
            if target is None and time.monotonic() >= reuse:
                target = wins[0]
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


def open_website(ctx: ToolContext, args: OpenWebsiteArgs) -> dict[str, Any]:
    """The system opens it, so it works in every default browser. Seeing the window is only
    for the next step: a browser that JARVIS does not know is no error."""
    site = all_sites().get(args.site)
    if site is None:
        raise ToolError(ErrorCode.INVALID_ARGS, "this site is not on the list")
    if args.search and not site.search:
        raise ToolError(ErrorCode.INVALID_ARGS, "this site cannot be searched this way")
    before = ctx.adapter.active_window()
    ctx.adapter.open_page(site.address(args.search or ""))
    begun = time.monotonic()
    while (waited := time.monotonic() - begun) < ctx.site_wait_s:
        _check_abort(ctx)
        active = ctx.adapter.active_window()
        if active is not None and active.process_name in BROWSER_PROCESSES:
            new = before is None or (active.hwnd, active.title) != (before.hwnd, before.title)
            if new or waited > ctx.site_wait_s / 3:
                return {"site": args.site, "focused": window_dict(active)}
        elif waited > ctx.site_wait_s / 3:  # open already, and stayed behind other windows
            # Only the person's own browser: another one would cover the page.
            default = ctx.apps.default_browser
            process = ctx.apps.entry(default).process_name if default else None
            wins = [w for w in ctx.adapter.list_windows() if w.process_name == process]
            if wins and ctx.adapter.focus_window(wins[0].hwnd):
                return {"site": args.site, "focused": window_dict(wins[0])}
        time.sleep(ctx.poll_interval_s)
    return {"site": args.site, "note": "opened in the default browser"}


def focus_window(ctx: ToolContext, args: AppArgs) -> dict[str, Any]:
    entry = _entry(ctx, args.app)
    win = _find_app_window(ctx, entry.process_name)
    if win is None:
        raise ToolError(
            ErrorCode.TOOL_FAILED,
            f"{args.app} has no open window; start it with open_application",
        )
    return {"app": args.app, **_focus(ctx, win)}


def switch_window(ctx: ToolContext, args: SwitchWindowArgs) -> dict[str, Any]:
    wanted = args.title.casefold()
    windows = ctx.adapter.list_windows()
    hits = [w for w in windows if w.title.casefold() == wanted]
    hits = hits or [w for w in windows if wanted in w.title.casefold()]
    if not hits:
        raise ToolError(ErrorCode.TOOL_FAILED, "no open window has this title")
    if len(hits) > 1:
        raise ToolError(
            ErrorCode.TOOL_FAILED, f"{len(hits)} windows match; use more of the exact title"
        )
    return _focus(ctx, hits[0])


def seen_element(ctx: ToolContext, ref: int) -> UiElement | None:
    return next((e for e in ctx.seen[1] if e.ref == ref), None) if ctx.seen else None


def _find_again(ctx: ToolContext, ref: int) -> UiElement:
    """The control the model picked, as it is on screen right now.

    Windows change between looking and clicking. The click goes ahead only if the
    same window is in front and the same control is still there; if several look
    alike (one "Delete" per row), it must also be in the same place.
    """
    old = seen_element(ctx, ref)
    if ctx.seen is None or old is None:
        raise ToolError(ErrorCode.INVALID_ARGS, "no element with this number in ui_elements")
    hwnd = ctx.seen[0]
    active = ctx.adapter.active_window()
    if active is None or active.hwnd != hwnd:
        raise ToolError(ErrorCode.FOCUS_MISMATCH, "another window came to the front; look again")
    now = [e for e in ctx.adapter.ui_elements(hwnd) if e.same_control(old)]
    unique = sum(e.same_control(old) for e in ctx.seen[1]) == 1
    if not (unique and len(now) == 1):
        now = [e for e in now if e.rect == old.rect]
    if len(now) != 1:
        raise ToolError(ErrorCode.TOOL_FAILED, f"{old.label()} moved or is gone; look again")
    if not now[0].enabled:
        raise ToolError(ErrorCode.TOOL_FAILED, f"{old.label()} is greyed out right now")
    return now[0]


def click_element(ctx: ToolContext, args: ClickElementArgs) -> dict[str, Any]:
    _check_input_target(ctx, args)
    element = _find_again(ctx, args.element)
    x, y = element.center
    _check_point(ctx, x, y)
    ctx.adapter.mouse_click(x, y, args.button, args.count)
    return {"clicked": element.label(), "x": x, "y": y}


def click_sequence(ctx: ToolContext, args: ClickSequenceArgs) -> dict[str, Any]:
    done: list[str] = []
    for ref in args.elements:
        _check_abort(ctx)
        try:
            # Every click is checked afresh: the window may change on the way.
            one = ClickElementArgs(element=ref, expected_process=args.expected_process)
            done.append(click_element(ctx, one)["clicked"])
        except ToolError as e:
            so_far = ", ".join(done) or "nothing"
            raise ToolError(e.code, f"clicked {so_far}; then stopped: {e.message}") from None
        time.sleep(ctx.click_gap_s)
    return {"clicked_in_order": done}


def type_into(ctx: ToolContext, args: TypeIntoArgs) -> dict[str, Any]:
    """Click a text box, type, and report what the box contains afterwards."""
    _check_input_target(ctx, args)
    box = _find_again(ctx, args.element)
    if box.role not in ("edit", "document", "combobox"):
        raise ToolError(ErrorCode.INVALID_ARGS, f"{box.label()} is not a text box")
    x, y = box.center
    _check_point(ctx, x, y)
    ctx.adapter.mouse_click(x, y)
    time.sleep(ctx.click_gap_s)
    _check_input_target(ctx, args)  # the click may have opened something else
    ctx.adapter.press_keys(["ctrl", "a"] if args.replace else ["ctrl", "end"])
    ctx.adapter.type_text(args.text)
    time.sleep(ctx.click_gap_s)
    hwnd = ctx.seen[0] if ctx.seen else 0
    wanted = " ".join(args.text.split())
    deadline = time.monotonic() + ctx.typed_wait_s
    while True:
        found = ctx.adapter.ui_elements(hwnd)
        after = [e for e in found if e.same_control(box) and e.rect == box.rect]
        # Some boxes never show it as it was typed, like the one for a password.
        there = any(wanted in " ".join(e.value.split()) for e in after)
        if there or time.monotonic() >= deadline:
            break
        time.sleep(ctx.poll_interval_s)
    return {
        "typed_into": box.label(),
        "box_now_contains": after[0].value if len(after) == 1 else "unknown; look at the screen",
    }


def _memory(ctx: ToolContext) -> MemoryStore:
    if ctx.memory is None:
        raise ToolError(ErrorCode.TOOL_FAILED, "memory is not available")
    return ctx.memory


def remember(ctx: ToolContext, args: RememberArgs) -> dict[str, Any]:
    try:
        return {"remembered": True, "memory_id": _memory(ctx).add(args.fact)}
    except MemoryFullError as e:
        raise ToolError(ErrorCode.TOOL_FAILED, str(e)) from None


def forget(ctx: ToolContext, args: ForgetArgs) -> dict[str, Any]:
    if not _memory(ctx).forget(args.memory_id):
        raise ToolError(ErrorCode.INVALID_ARGS, "no memory with this number")
    return {"forgotten": args.memory_id}


def save_routine(ctx: ToolContext, args: SaveRoutineArgs) -> dict[str, Any]:
    if ctx.routines is None:
        raise ToolError(ErrorCode.TOOL_FAILED, "routines are not available")
    if ctx.finished is None:
        raise ToolError(ErrorCode.TOOL_FAILED, "there is no finished task to save yet")
    request, steps = ctx.finished
    try:
        ctx.routines.save(args.name, request, steps)
    except RoutineError as e:
        raise ToolError(ErrorCode.INVALID_ARGS, str(e)) from None
    return {"saved_routine": args.name, "steps": len(steps)}


READ_CHARS = 6000


def _may_read(ctx: ToolContext) -> None:
    if not ctx.may_read_screen:
        raise ToolError(ErrorCode.POLICY_DENIED, "reading the screen is turned off in settings")


def read_window(ctx: ToolContext, args: ReadWindowArgs) -> dict[str, Any]:
    """The text of the window in front, also what is scrolled out of sight."""
    _may_read(ctx)
    window = ctx.adapter.active_window()
    if window is None:
        raise ToolError(ErrorCode.TOOL_FAILED, "there is no window in front")
    text = ctx.adapter.window_text(window.hwnd, args.start + READ_CHARS + 1)
    part = text[args.start : args.start + READ_CHARS]
    if not part:
        raise ToolError(ErrorCode.TOOL_FAILED, "this window has no (more) readable text")
    out: dict[str, Any] = {"text": part}
    if len(text) > args.start + READ_CHARS:
        out["continues_at"] = args.start + READ_CHARS
    return out


def look_closer(ctx: ToolContext, args: LookCloserArgs) -> dict[str, Any]:
    """Only notes the place: the picture is taken together with the next look."""
    _may_read(ctx)
    vs = ctx.adapter.virtual_screen()
    left = max(vs.left, min(args.x, vs.right - args.width))
    top = max(vs.top, min(args.y, vs.bottom - args.height))
    right, bottom = min(left + args.width, vs.right), min(top + args.height, vs.bottom)
    ctx.closeup = Rect(left, top, right, bottom)
    return {"closeup": "attached to the next observation"}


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
            "Start an app from allowed_apps or other_installed_apps and focus its window.",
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
            "open_website",
            "Open the start page of a well-known site in the user's own browser. One of: "
            + ", ".join(all_sites())
            + ".",
            OpenWebsiteArgs,
            open_website,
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
            "switch_window",
            "Bring any open window to the front by its title (from open_windows).",
            SwitchWindowArgs,
            switch_window,
            False,
        ),
        ToolSpec(
            "click_element",
            "Click a control from ui_elements by its number. Preferred over mouse_click.",
            ClickElementArgs,
            click_element,
            True,
        ),
        ToolSpec(
            "click_sequence",
            "Click several controls of the window in front, in order, in one step "
            "(e.g. the keys of a calculator). Never include a control you cannot see yet.",
            ClickSequenceArgs,
            click_sequence,
            True,
        ),
        ToolSpec(
            "type_into",
            "Click a text box from ui_elements and type into it, in one step. replace=true "
            "overwrites what is there, otherwise the text is added at the end.",
            TypeIntoArgs,
            type_into,
            True,
        ),
        ToolSpec(
            "remember",
            "Save one lasting fact, only when the user asks you to remember it.",
            RememberArgs,
            remember,
            False,
        ),
        ToolSpec(
            "forget",
            "Delete a saved fact by its number, only when the user asks.",
            ForgetArgs,
            forget,
            False,
        ),
        ToolSpec(
            "save_routine",
            "Keep the steps of the request finished just before this one as a routine, only "
            "when the user asks to save them. Saying its name later repeats them.",
            SaveRoutineArgs,
            save_routine,
            False,
        ),
        ToolSpec(
            "read_window",
            "Read the text of the window in front, also the part that is scrolled out of "
            "sight (web page, document, mail). For summaries and questions about it.",
            ReadWindowArgs,
            read_window,
            False,
        ),
        ToolSpec(
            "look_closer",
            "Get an enlarged picture of one part of the screen with the next observation, "
            "when something is too small to read or to click safely.",
            LookCloserArgs,
            look_closer,
            False,
        ),
        ToolSpec(
            "mouse_move", "Move the cursor to screen coordinates.", PointArgs, mouse_move, True
        ),
        ToolSpec(
            "mouse_click",
            "Click at screen coordinates, when ui_elements does not list the target.",
            MouseClickArgs,
            mouse_click,
            True,
        ),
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
