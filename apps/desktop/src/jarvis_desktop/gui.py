"""The JARVIS window (JARVIS.exe): everything a non-technical user needs.

The first run is one page: scan the QR code with a phone. After that only the water ball
stays on the screen (island.py). Clicking it, or starting JARVIS again, opens this window:
a menu with STOP on the left, and on the right the page that was chosen there.

The agent runs in a background thread of this process; the window talks to it
through the loopback API (see controller.py). The GUI-free logic lives in
controller.py and in the small pure functions below, which are unit tested.
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import logging
import os
import signal
import sys
import threading
import time
import tkinter as tk
import urllib.error
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from functools import partial
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Literal

from jarvis_desktop import __version__, sign_in
from jarvis_desktop import window_kit as kit
from jarvis_desktop.client import AgentClient, open_here
from jarvis_desktop.config import (
    ConfigError,
    Settings,
    default_data_dir,
    make_folder,
    write_setting,
)
from jarvis_desktop.controller import PAID_MODELS, Controller, Pairing, qr_matrix
from jarvis_desktop.key_help import KEY_HELP, OTHER_ADDRESSES
from jarvis_desktop.languages import OWN_NAMES, right_to_left, said, tr
from jarvis_desktop.logging_setup import configure_logging
from jarvis_desktop.note import Action, from_here, note_for, pending
from jarvis_desktop.security.secrets import GEMINI, OTHER
from jarvis_desktop.tools import package
from jarvis_desktop.update import RELEASES, UpdateError, Updates, kind
from jarvis_desktop.water_ball import WaterBall
from jarvis_desktop.window_kit import (
    ACCENT,
    AMBER,
    BG,
    CHROME,
    GREEN,
    MUTED,
    RED_TEXT,
    Panel,
    Rows,
    Scroller,
    Words,
    button,
    link,
    px,
)

log = logging.getLogger("jarvis_desktop")

DESKTOP = sys.platform in ("win32", "linux", "darwin")  # where it has its ball and its voice
_MAC = sys.platform == "darwin"
LOCAL = "local"  # the page for the user's own AI, next to the key services
OWN_AI = "An AI on this PC"
RELEASES_URL = f"{RELEASES}/latest"
REPORT_URL = "https://github.com/ampfibi1/Jarvis/issues/new?template=bug.yml"
TALK_KEYS = ("Control", "Option", "J") if _MAC else ("Ctrl", "Alt", "J")
STOP_KEYS = (*TALK_KEYS[:2], "Shift", "S")
_SIGNS = {"Control": "⌃", "Option": "⌥", "Shift": "⇧"} if _MAC else {}  # as in every menu
MICROPHONE_SETTINGS = "ms-settings:privacy-microphone"
VOICE_SETTINGS = "ms-settings:speech"

Tab = Literal["home", "devices", "ai", "settings"]
Page = Literal["pair", "home", "devices", "ai", "settings"]
MENU: tuple[tuple[Tab, str], ...] = (
    ("home", "Home"),
    ("devices", "Devices"),
    ("ai", "Talking and AI"),
    ("settings", "Settings"),
)


OFFLINE_S = 15  # then the first page says why there is no code
LOG_MAX = 5_000_000  # of the window's log, in bytes; the one before is kept


def _redirect_stdio(data_dir: Path) -> None:
    """Windowed builds have no console: send output to a log file instead."""
    if sys.stderr is None or sys.stdout is None:
        logs = data_dir / "logs"
        make_folder(logs)
        path = logs / "jarvis-window.log"
        with contextlib.suppress(OSError):  # not there yet, or still in use
            if path.stat().st_size > LOG_MAX:
                path.replace(logs / "jarvis-window.old.log")
        stream = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def page(set_up: bool, tab: Tab) -> Page:
    """What the window shows. ``set_up``: a phone is connected, or there is an AI to talk to
    at the PC. Seeing and controlling the PC needs no AI, so a missing key never stands
    between the installation and the QR code."""
    return tab if set_up or tab == "ai" else "pair"


def window_size(wide: int, high: int, scale: float) -> tuple[int, int]:
    """Wide like other PC programs. Leaves room for the water ball above and the taskbar."""
    return (
        min(round(1080 * scale), wide - 2 * round(40 * scale)),
        min(round(680 * scale), high - 2 * round(72 * scale)),
    )


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def when_text(stamp: str, now: datetime) -> str:
    """When a task was given, as short as it can be said."""
    try:
        then = datetime.fromisoformat(stamp)
    except ValueError:
        return ""
    if then.tzinfo is not None:
        then = then.astimezone().replace(tzinfo=None)
    days = (now.date() - then.date()).days
    if days <= 0:
        return then.strftime("%H:%M")
    return tr("Yesterday") if days == 1 else f"{then.day} {tr(MONTHS[then.month - 1])}"


def task_view(state: str) -> tuple[str, str]:
    """(words, colour) for how a task went."""
    return {
        "completed": (tr("Done"), GREEN),
        "failed": (tr("Not finished"), RED_TEXT),
        "cancelled": (tr("Cancelled"), MUTED),
        "awaiting_approval": (tr("Waiting for you"), AMBER),
        "needs_user_input": (tr("Waiting for you"), AMBER),
        "paused": (tr("Paused"), AMBER),
        "connection_lost": (tr("Paused"), AMBER),
    }.get(state, (tr("Working"), ACCENT))


def connection_text(relay: bool, relay_online: bool, direct_online: bool) -> str:
    """How phones reach this PC right now."""
    if relay_online:
        return tr("From anywhere, end-to-end encrypted")
    if direct_online:
        if relay:
            return tr("On the same Wi-Fi, end-to-end encrypted. Reconnecting for other networks…")
        return tr("On the same Wi-Fi, end-to-end encrypted")
    return tr("Waiting for the internet connection…") if relay else tr("Not connected")


def status_view(
    status: dict[str, Any] | None, phone: bool = True, talk: bool = False
) -> tuple[str, str, str]:
    """(short label, colour, sentence) for the agent status. ``phone``: one is connected;
    ``talk``: this PC has a Talk button."""
    if status is None:
        return tr("Offline"), RED_TEXT, tr("JARVIS is not running. Close and reopen this window.")
    if status.get("state") == "stopped":
        return tr("Stopped"), RED_TEXT, tr("Nothing will run until you press Resume.")
    # The agent keeps reporting the last task after it ends.
    task = status.get("active_task")
    if task and task.get("state") not in ("completed", "failed", "cancelled"):
        if task.get("state") in ("awaiting_approval", "needs_user_input"):
            asks = (
                tr("JARVIS has a question. Answer it at the top of the screen.")
                if from_here(task)
                else tr("JARVIS has a question. Answer it on your phone.")
            )
            return tr("Waiting for you"), AMBER, asks
        if task.get("state") in ("paused", "connection_lost"):
            if from_here(task):
                return (
                    tr("Paused"),
                    AMBER,
                    tr("The task waits. Continue it at the top of the screen."),
                )
            return tr("Paused"), AMBER, tr("The task waits. Continue it on your phone.")
        return tr("Working"), ACCENT, tr("Doing a task. Press STOP to end it.")
    if phone_only := status.get("handed_to"):
        text = tr("Only {name} uses JARVIS now. This PC does not listen.", name=phone_only["name"])
        return tr("Handed over"), ACCENT, text
    if status.get("planner") == "not_configured":
        return tr("Ready"), GREEN, tr("Your phone can see and control this PC.")
    if talk:
        if phone:
            return tr("Ready"), GREEN, tr("Press Talk and say what to do, or use your phone.")
        return tr("Ready"), GREEN, tr("Press Talk and say what to do.")
    if not phone:
        return (
            tr("Ready"),
            GREEN,
            tr("Connect a phone, or turn on talking on this PC in the settings."),
        )
    return tr("Ready"), GREEN, tr("Your phone can give instructions.")


def countdown_text(seconds_left: float) -> str:
    left = max(0, int(seconds_left))
    return f"{left // 60}:{left % 60:02d}"


def _open(url: str) -> Callable[..., None]:
    def handler(*_args: Any) -> None:
        package.open_page(url)

    return handler


class QrPanel:
    """How to pair, the QR code, the one-time code and a countdown.

    Used by the setup and by the page with the devices.
    """

    SIZE = 232

    def __init__(self, parent: tk.Misc, explain: bool = True) -> None:
        self.pairing: Pairing | None = None
        self.explain = explain
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.steps = ttk.Frame(self.frame, style="Card.TFrame")
        self.steps.pack(fill="x")
        self.size = px(self.SIZE)
        self.tile = ttk.Frame(self.frame, style="Card.TFrame", padding=px(12))
        self.tile.pack(pady=(px(16), px(12)))
        self.canvas = tk.Canvas(
            self.tile, width=self.size, height=self.size, bg=kit.CARD, highlightthickness=0
        )
        self.canvas.pack()
        # In the place of the code while there is none: an empty white box looks broken.
        self.why_lbl = ttk.Label(
            self.tile,
            style="Card.Muted.TLabel",
            wraplength=self.size,
            justify="center",
            anchor="center",
        )
        self.info_lbl = ttk.Label(self.frame, text="", style="Card.Muted.TLabel")
        self.info_lbl.pack(pady=(px(2), 0))
        self.way_out = ttk.Frame(self.frame, style="Card.TFrame")  # when no code comes
        self.refresh()

    def step_lines(self) -> tuple[tuple[str, str | None, str | None], ...]:
        """(text, link text, link) for each step."""
        for_app = self.pairing is not None and not self.pairing.browser
        if not self.explain and not for_app:
            return ()
        if not for_app and self.pairing is not None:
            return (
                (tr("Scan this with your phone's camera. JARVIS opens."), None, None),
                (tr("The phone then shows how to keep it as an app"), None, None),
            )
        return (
            (tr("Install the JARVIS app on your phone"), tr("Download APK"), RELEASES_URL),
            (tr("Open it on the same Wi-Fi and tap Scan QR code"), None, None),
        )

    def show(self, pairing: Pairing) -> None:
        self.pairing = pairing
        self.way_out.pack_forget()
        self.refresh()
        self.tick()

    def refresh(self) -> None:
        for child in self.steps.winfo_children():
            child.destroy()
        for n, (text, link_text, url) in enumerate(self.step_lines(), 1):
            row = ttk.Frame(self.steps, style="Card.TFrame")
            row.pack(fill="x", pady=px(2))
            number = ttk.Label(row, text=str(n), style="Card.Muted.TLabel")
            number.config(width=3)
            number.pack(side="left")
            ttk.Label(row, text=text, style="Card.Text.TLabel").pack(side="left")
            if link_text and url:
                link(row, link_text, _open(url)).pack(side="left", padx=(px(8), 0))
        if self.pairing is not None:
            self.draw(self.pairing.link)

    def draw(self, text: str) -> None:
        self.canvas.delete("all")
        if not text:
            return
        self.why_lbl.place_forget()
        self.tile.config(style="Tile.TFrame")
        self.canvas.config(bg="white")
        m = qr_matrix(text, border=2)  # the white tile adds the rest
        cell = max(1, self.size // len(m))
        off = (self.size - cell * len(m)) // 2
        for y, row in enumerate(m):
            for x, dark in enumerate(row):
                if dark:
                    self.canvas.create_rectangle(
                        off + x * cell,
                        off + y * cell,
                        off + (x + 1) * cell,
                        off + (y + 1) * cell,
                        fill="black",
                        width=0,
                    )

    def offer(
        self, message: str, label: str = "", action: Callable[[], None] | None = None
    ) -> None:
        """Why there is no code, and what one can do."""
        self.clear(message)
        for child in self.way_out.winfo_children():
            child.destroy()
        if action is not None:
            button(self.way_out, label, action).pack()
            self.way_out.pack(pady=(px(12), 0))

    def waiting(self) -> bool:
        """Still on the screen, without a code."""
        return self.pairing is None and bool(self.frame.winfo_exists())

    def tick(self) -> None:
        p = self.pairing
        if p is None:
            return
        left = p.expires_at - time.monotonic()
        if left <= 0:
            self.clear(tr("This code expired. Press New code for another."))
        else:
            self.info_lbl.config(text=tr("Works once, for {time}", time=countdown_text(left)))

    def clear(self, message: str = "") -> None:
        self.pairing = None
        self.canvas.delete("all")
        self.tile.config(style="Card.TFrame")
        self.canvas.config(bg=kit.CARD)
        self.info_lbl.config(text="")
        self.why_lbl.config(text=message)
        self.why_lbl.place(relx=0.5, rely=0.5, anchor="center")


class JarvisWindow:
    def __init__(self, root: tk.Tk, controller: Controller, runtime: Any) -> None:
        self.root = root
        self.c = controller
        self.runtime = runtime
        self.status: dict[str, Any] | None = None
        self.status_loaded = False
        self.devices: list[dict[str, Any]] = []
        self.devices_loaded = False
        self.view: tuple[Any, ...] = ()
        self.qr: QrPanel | None = None
        self.tasks: list[dict[str, Any]] = []
        self.live: list[Callable[[], None]] = []  # what changes on this page while it is open
        self._known_devices: set[str] | None = None
        self.tab: Tab = "home"
        self._adding = False  # the code for another device is open
        self._offline_since: float | None = None  # no way for a phone to get here
        self.server_failed: Callable[[], bool] = lambda: False
        self._failure_shown = False
        self.ai_wanted = threading.Event()  # a phone asked for the AI page
        self._key_service: str | None = None  # whose instructions are open
        self._key_busy = False
        self._direct_lock = threading.Lock()
        self._want_direct = controller.settings.direct

        self.talk = controller.talk()
        self.talk_wanted = threading.Event()  # the keys for it were pressed
        self.talk_keys: Any = None
        self.permissions: tuple[bool, bool] | None = None  # on a Mac: (mouse and keys, screen)
        self.note: Any = None  # the words under the ball

        self.updates = Updates(
            controller.settings.data_dir, lambda: self.c.settings.auto_update, kind()
        )

        self.island: Any = None
        self.door: Any = None  # the water between the ball and this window
        self._hidden = False  # only the water ball is on the screen
        self._last_error = ""

        root.title("JARVIS")
        root.configure(bg=CHROME)
        kit.setup(root)
        # In the middle of the display, clear of the water ball above and the taskbar below.
        wide, high = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = window_size(wide, high, px(100) / 100)
        x, y = (wide - width) // 2 - px(7), (high - height) // 2 - px(16)  # less the window's frame
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(min(px(860), width), min(px(520), height))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._set_icon()
        kit.dark_frame(root, CHROME)

        self.side = self._menu(root)
        self.sheet = ttk.Frame(root, style="Sheet.TFrame", padding=px(5))
        self._place_sheet()
        self.body = Scroller(self.sheet)

        self.render()
        self.root.after(300, self.poll)

    def _place_sheet(self) -> None:
        self.sheet.pack(side="right", fill="both", expand=True, padx=px(8), pady=(0, px(8)))

    def _menu(self, root: tk.Tk) -> ttk.Frame:
        """Where to go, how JARVIS is, and STOP: the same on every page."""
        side = ttk.Frame(root, style="Side.TFrame", width=px(232))
        side.pack_propagate(False)
        name = ttk.Frame(side, style="Side.TFrame")
        name.pack(fill="x", padx=px(24), pady=(px(12), px(24)))
        ttk.Label(name, image=kit.photo(root, kit.mark, 24), style="Side.TLabel").pack(side="left")
        ttk.Label(name, text="JARVIS", style="Side.Name.TLabel", font=kit.font(12, True)).pack(
            side="left", padx=(px(10), 0)
        )
        self.chosen = tk.StringVar(value=self.tab)
        for tab, title in MENU:
            quiet, bright = (kit.photo(root, kit.icon, tab, c, 18) for c in (MUTED, kit.TEXT))
            icons: Any = (str(quiet), "selected", str(bright))
            ttk.Radiobutton(
                side,
                text=tr(title),
                value=tab,
                variable=self.chosen,
                command=partial(self.go, tab),
                style="Nav.TRadiobutton",
                image=icons,
                compound=kit.start(),
                cursor="hand2",
            ).pack(fill="x", padx=px(12), pady=px(1))

        keys = ttk.Frame(side, style="Side.TFrame")
        keys.pack(side="bottom", pady=(px(10), px(20)))
        kit.keep_order(keys)
        for key in STOP_KEYS:
            ttk.Label(keys, text=_SIGNS.get(key, key), style="Key.TLabel").pack(
                side="left", padx=px(2)
            )
        button(side, tr("STOP"), self.stop, "Stop").pack(side="bottom", fill="x", padx=px(12))
        state = ttk.Frame(side, style="Side.TFrame")
        state.pack(side="bottom", fill="x", padx=px(20), pady=(0, px(12)))
        self.state_dot = ttk.Label(state, style="Side.TLabel")
        self.state_dot.pack(side="left", padx=(0, px(8)))
        self.state_lbl = ttk.Label(state, text=tr("Starting"), style="Side.Text.TLabel")
        self.state_lbl.pack(side="left")
        self.update_btn = button(side, "", self.update_jarvis, "Primary")
        self._above_state = state
        return side

    # --- helpers -----------------------------------------------------------------
    def _set_icon(self) -> None:
        # Not next to this file: in the setup files it lies elsewhere than the package.
        icon = kit.ASSETS / "jarvis.png"
        try:
            self._icon = tk.PhotoImage(file=str(icon))
            self.root.iconphoto(True, self._icon)
        except (tk.TclError, OSError) as e:
            log.warning("no window icon: %s", e)

    def in_background(self, work: Callable[[], Any], done: Callable[[Any], None]) -> None:
        def runner() -> None:
            try:
                result = work()
            except Exception as e:  # shown to the user, never crashes the window
                log.exception("background action failed")
                result = e
            with contextlib.suppress(RuntimeError, tk.TclError):  # window already closed
                self.root.after(0, lambda: done(result))

        threading.Thread(target=runner, daemon=True).start()

    @property
    def page(self) -> Page:
        return page(self.set_up, self.tab)

    # --- the water ball --------------------------------------------------------------
    @property
    def set_up(self) -> bool:
        return bool(self.devices) or self.c.has_ai()

    def settle(self) -> None:
        """Show the bar once setup is finished, and the window while it is not."""
        if not self.devices_loaded:
            return
        ball = self.set_up and self.c.settings.island and self.island is None
        # With a phone the PC is out of the way now. Without one, Talk is in this window.
        if ball and self.start_island() and self.devices:
            self.hide()
        if self._hidden and self.island is None:
            self.show()
        elif self._hidden and not self.has_ball:  # something of JARVIS must be on the screen
            self._hidden = False
            self.root.iconify()

    def start_island(self) -> bool:
        if not DESKTOP:
            return False
        try:
            if sys.platform == "linux":
                from jarvis_desktop.island_x11 import X11Island as Ball
            elif sys.platform == "darwin":
                from jarvis_desktop.island_mac import MacIsland as Ball
            else:
                from jarvis_desktop.island_window import IslandWindow as Ball

            self.island = Ball(
                self.root,
                lambda: None if self.server_failed() else self.c.live_status(),
                self.show,
                self.ball_away,
                lambda: self.talk.loudness if self.talk.on else None,
            )
        except Exception:  # JARVIS works without it
            log.exception("the water ball could not start")
            return False
        if sys.platform != "win32":
            return True
        try:
            from jarvis_desktop.water_door import WaterDoor

            self.door = WaterDoor(self.root, self.island)
        except Exception:  # then the window opens like any other
            log.exception("the water between ball and window could not start")
        return True

    @property
    def has_ball(self) -> bool:
        return self.island is not None and bool(self.island.works)

    def let_through(self, x: int, y: int) -> None:
        """JARVIS is about to use the mouse there. Called from the agent's thread."""
        for ours in (self.island, self.door, self.note):
            if ours is not None:
                ours.let_through(x, y)

    @property
    def is_open(self) -> bool:
        return not self._hidden and str(self.root.state()) in ("normal", "zoomed")

    def ball_away(self, mode: str) -> bool:
        """While this window is open it is the ball. JARVIS at work behind another program
        still shows itself at the top."""
        if self.door is not None and self.door.holds_ball:
            return True
        return self.is_open and (mode == "idle" or self.in_front())

    def in_front(self) -> bool:
        try:
            return self.root.focus_displayof() is not None
        except KeyError:  # a part of Tk that Python has no name for has it
            return True

    def stop_island(self) -> None:
        if self.island is not None:
            if self.door is not None:
                self.door.destroy()
                self.door = None
            self.island.close()
            self.island = None

    def toggle_full_access(self) -> None:
        on = not self.full_access
        if on and not self.sure(
            tr("Give JARVIS full access?"),
            tr(
                "It will then click, type, send, delete, buy and open things for your request "
                "without asking you first. It can make mistakes, and text on a web page may "
                "mislead it. This also holds for requests from your phones. You can press STOP "
                "at any time, and turn this off here."
            ),
            tr("Turn on"),
        ):
            self.full_on.set(False)
            return
        self.c.set_full_access(on)
        self.render(force=True)

    def toggle_ask_each(self) -> None:
        self.c.set_ask_every_click(self.ask_each.get())

    def toggle_sign_in(self) -> None:
        try:
            sign_in.set_on(self.sign_in_on.get())
        except OSError:
            log.exception("the entry for the sign-in could not be saved")
            self.sign_in_on.set(sign_in.is_on())
            self._explain(tr("The setting could not be saved. Is the disk full?"))

    def toggle_island(self) -> None:
        on = not self.c.settings.island
        self.c.set_island(on)
        if on:
            self.start_island()
        else:
            self.stop_island()

    def hide(self) -> None:
        """The window becomes the water ball."""
        moves = self.is_open and self.root.winfo_viewable() and self._water_moves()
        self._hidden = True
        if moves:
            self.door.close(lambda: None)
        elif self.door is None or not self.door.holds_ball:
            self.root.withdraw()
            self._give_way()

    def _give_way(self) -> None:
        if _MAC and self.root.winfo_exists():
            from jarvis_desktop import overlay_mac

            self.root.after(100, partial(self.safely, overlay_mac.give_way))

    def show(self) -> None:
        """The water ball becomes the window."""
        moves = self._hidden and self._water_moves()
        self._hidden = False
        if moves:
            self.door.open(lambda: None)
        elif self.door is None or not self.door.holds_ball:
            self.root.deiconify()
            self.root.lift()
            if _MAC:
                from jarvis_desktop import overlay_mac

                overlay_mac.come_forward()
            self.root.focus_force()

    # --- what macOS lets JARVIS do --------------------------------------------------------
    def watch_permissions(self) -> None:  # pragma: no cover - Mac only
        """The person switches them on in the settings of macOS, while JARVIS runs."""
        from jarvis_desktop.tools import mac

        now = mac.allowed()
        if now != self.permissions:
            before, self.permissions = self.permissions, now
            if now[0] and before is not None and not before[0]:  # the keys work from now on
                self.runtime.start_hotkey()
                self.set_keys()
            self.render(force=True)
        self.root.after(1000, partial(self.safely, self.watch_permissions))

    def _permissions(self) -> None:
        """What is still missing, with a button to each setting."""
        mouse, screen = self.permissions or (True, True)
        if mouse and screen:
            return
        from jarvis_desktop.tools import mac

        self._section(tr("macOS asks you first"))
        rows = Rows(self.body)
        for allowed, title, text, name in (
            (
                mouse,
                tr("Let JARVIS use the mouse and the keyboard"),
                tr("Switch JARVIS on in the list that opens, under Accessibility"),
                "Accessibility",
            ),
            (
                screen,
                tr("Let JARVIS see the screen"),
                tr("Switch JARVIS on in the list that opens. Then quit JARVIS and open it again"),
                "ScreenCapture",
            ),
        ):
            if not allowed:
                button(rows.row(title, text), tr("Allow"), partial(mac.ask_for, name)).pack()

    # --- talking at this PC -------------------------------------------------------------
    def start_talking(self) -> None:
        """The keys and the note. Not before the window runs: tests do without."""
        if sys.platform == "linux":
            from jarvis_desktop.island_x11 import X11Note

            self.note = X11Note(self.root, self.answer_note)
        elif sys.platform == "darwin":
            from jarvis_desktop.island_mac import MacNote

            self.note = MacNote(self.root, self.answer_note)
        elif sys.platform == "win32":
            from jarvis_desktop.note_window import NoteWindow

            self.note = NoteWindow(self.root, self.answer_note)
        self.c.before_pointer(self.let_through)
        self.set_keys()
        self.follow_talk()

    def set_keys(self) -> None:
        """The shortcut works while talking on this PC is switched on."""
        if self.talk_keys is not None:
            self.talk_keys.close()
            self.talk_keys = None
        if self.c.settings.pc_voice and DESKTOP:
            from jarvis_desktop.runtime import talk_hotkey

            keys = talk_hotkey(self.talk_wanted.set)
            if keys.start():
                self.talk_keys = keys
            else:
                log.warning("another program uses the keys for talking")

    def safely(self, work: Callable[[], object]) -> None:
        """For what repeats: one error must not end it, or the window stands still and the
        keys are dead until JARVIS starts again."""
        try:
            work()
        except Exception as e:
            if repr(e) != self._last_error:  # not ten times a second
                self._last_error = repr(e)
                log.exception("the window had a problem")

    def follow_talk(self) -> None:
        if self.talk_wanted.is_set():
            self.talk_wanted.clear()
            self.safely(self.toggle_talk)
        self.safely(self.update_note)
        self.root.after(100, self.follow_talk)

    def update_note(self) -> None:
        if self.note is None:
            return
        status = self.c.live_status()
        moving = self.door is not None and self.door.holds_ball
        self.note.show(None if moving else note_for(self.talk.view, status), pending(status))

    def toggle_talk(self) -> None:
        """The Talk button and the keys. The window makes room: JARVIS works in the program
        that was in front before it."""
        if self.talk.on:
            self.talk.end()
            return
        self.talk.start()
        if self.is_open and self.note is not None:
            if self.island is not None:
                self.hide()
            else:
                self.root.iconify()
                self._give_way()

    def answer_note(self, action: Action, approval: str | None) -> None:
        """A button on the note was pressed."""
        if action == "talk":
            self.talk.start()
        elif action == "end":
            self.talk.end()
            self.talk.forget()
        elif action == "ai":
            self.talk.forget()
            self.open_ai()
            self.show()
        elif action == "resume":
            self.talk.forget()
            self.resume()
        elif action == "microphone":
            self.talk.forget()
            open_sound_settings()
        elif action == "take_back":
            self.talk.forget()
            self.take_back()
        elif action == "continue":
            self.in_background(self.c.resume_task, self._explain)
        else:
            now = pending(self.c.live_status())
            if now is None or now["approval_id"] != approval:
                return  # answered on the phone meanwhile, or too late
            self.in_background(lambda: self.c.answer_approval(now, action), self._explain)

    def _explain(self, problem: Any) -> None:
        if problem:
            kit.ask(self.root, tr("That did not work"), said(str(problem)))

    def toggle_pc_voice(self) -> None:
        self.c.set_pc_voice(not self.c.settings.pc_voice)
        if not self.c.settings.pc_voice:
            self.talk.end()
        self.set_keys()

    def toggle_speak(self) -> None:
        self.c.set_speak(not self.c.settings.speak)

    def use_without_phone(self) -> None:
        """From the first page: talking at the PC needs only the AI key."""
        self.open_ai()

    def _water_moves(self) -> bool:
        return self.door is not None and bool(self.door.possible())

    def watch_show_requests(self, asked: Callable[[], bool]) -> None:
        """Starting JARVIS a second time opens this window."""
        if asked():
            self.safely(self.show)
        self.root.after(400, lambda: self.watch_show_requests(asked))

    def watch_ai_requests(self) -> None:
        self.safely(self._answer_ai_request)
        self.root.after(400, self.watch_ai_requests)

    def _answer_ai_request(self) -> None:
        if not self.ai_wanted.is_set():
            return
        self.ai_wanted.clear()
        if self.page != "ai":
            self.open_ai()
        self.show()

    # --- rendering -----------------------------------------------------------------
    def render(self, force: bool = False) -> None:
        self.settle()
        view: tuple[Any, ...]
        if not self.devices_loaded:
            view = ("loading",)
        elif self.page in ("home", "devices"):
            ids = tuple(d["device_id"] for d in self.devices)
            view = (self.page, self.set_up, ids, self.handed_to, self.full_access)
        else:
            view = (self.page, self.set_up)
        if view == self.view and not force:
            self.update_dynamic()
            return
        self.view = view
        self.qr = None
        self.live = []
        self.chosen.set(self.tab)
        if self.set_up:
            self.side.pack(side="left", fill="y", before=self.sheet)
            self.sheet.pack_configure(padx=(0, px(8)))
        else:  # the first page is about one thing
            self.side.pack_forget()
            self.sheet.pack_configure(padx=px(8))
        draw = {
            "loading": self.render_loading,
            "pair": self.render_pairing,
            "home": self.render_home,
            "devices": self.render_devices,
            "ai": self.render_ai,
            "settings": self.render_settings,
        }[view[0]]
        self.body.centred = view[0] in ("loading", "pair")
        with self.body.new_page():
            ttk.Frame(self.body, height=px(28)).pack()
            draw()
            self.update_dynamic()

    def go(self, tab: Tab) -> None:
        self.tab, self._key_service, self._adding = tab, None, False
        self.render(force=True)

    def render_loading(self) -> None:
        ttk.Label(self.body, text=tr("Starting JARVIS…"), style="Muted.TLabel").pack()

    def render_ai(self) -> None:
        if self._key_service == LOCAL:
            self.render_own_ai()
        elif self._key_service is not None:
            self.render_key_help(self._key_service)
        else:
            self.render_services()

    def _heading(self, title: str, text: str = "") -> None:
        """What this page is for, above its cards."""
        ttk.Label(self.body, text=title, style="Title.TLabel").pack(anchor="w")
        if text:
            Words(self.body, text, "Text.TLabel").pack(fill="x", pady=(px(4), 0))
        ttk.Frame(self.body, height=px(20)).pack()

    def _back(self, text: str, command: Callable[[], object]) -> None:
        """The way to the page before this one, at the top left."""
        b = button(
            self.body,
            text,
            command,
            "Page",
            image=kit.photo(self.body, kit.icon, kit.back(), MUTED, 14),
            compound=kit.start(),
        )
        b.pack(anchor="w", pady=(0, px(8)))

    def _columns(self, left: int, right: int) -> tuple[ttk.Frame, ttk.Frame]:
        """Two parts of the page side by side, this wide compared with each other."""
        both = ttk.Frame(self.body)
        both.pack(fill="x")
        parts = ttk.Frame(both), ttk.Frame(both)
        for n, (part, share) in enumerate(zip(parts, (left, right), strict=True)):
            column = 1 - n if right_to_left() else n
            both.columnconfigure(column, weight=share, uniform="part")
            part.grid(row=0, column=column, sticky="nsew", padx=(0, px(20)) if column == 0 else 0)
        return parts

    def open_ai(self, service: str | None = None) -> None:
        """Turn on talking and AI, or change it."""
        self.tab, self._key_service = "ai", service
        self.render(force=True)

    def close_ai(self) -> None:
        self.go("home")

    def choose_service(self, service: str | None) -> None:
        self._key_service = service
        self.render(force=True)

    def render_services(self) -> None:
        """Which AI to use. Its instructions open after the choice."""
        saved = self.c.saved_services()
        if not self.set_up:  # no menu yet
            self._back(tr("Back"), self.close_ai)
        self._heading(
            tr("Talking and AI"),
            tr(
                "Pick one, and the next page shows how. It takes about 2 minutes. With several "
                "keys, one takes over when another is busy."
            ),
        )
        rows, paid = None, False
        for service, help_ in KEY_HELP.items():
            if rows is None or help_.paid != paid:
                paid = help_.paid
                self._section(tr("Paid, with your own account") if paid else tr("Free"))
                rows = Rows(self.body)
            known = service in saved
            summary = tr(help_.summary)
            if known and paid:
                summary = self._paid_model(service)
            side = rows.row(tr(help_.title), summary, tr("Saved") if known else "")
            if known:
                remove = partial(self.remove_key, service)
                button(side, tr("Remove"), remove, "Ghost").pack(side="left", padx=(0, px(4)))
            button(
                side,
                tr("Change") if known else tr("Add key") if paid else tr("Get a key"),
                partial(self.choose_service, service),
                "Primary" if service == GEMINI and not known else "",
            ).pack(side="left")
        self._section(tr("On this PC"))
        rows = Rows(self.body)
        own = self.c.settings.local_ai
        side = rows.row(
            tr(OWN_AI),
            f"{own[1]}. {tr('Nothing from your screen leaves this PC.')}"
            if own
            else tr(
                "Ollama or LM Studio. Nothing from your screen leaves this PC, but it needs a "
                "strong graphics card."
            ),
            tr("In use") if own else "",
        )
        if own:
            button(side, tr("Remove"), partial(self.use_own_ai, None), "Ghost").pack(
                side="left", padx=(0, px(4))
            )
        button(
            side, tr("Change") if own else tr("Set up"), partial(self.choose_service, LOCAL)
        ).pack(side="left")
        self.key_msg = Words(self.body, style="Muted.TLabel")
        self.key_msg.pack(fill="x")

    def _numbered(self, parent: tk.Misc, steps: Sequence[str]) -> None:
        table = ttk.Frame(parent, style="Card.TFrame")
        table.pack(fill="x")
        words, numbers = (0, 1) if right_to_left() else (1, 0)
        table.columnconfigure(words, weight=1)
        for n, text in enumerate(steps, 1):
            ttk.Label(table, text=str(n), style="Card.Muted.TLabel").grid(
                row=n,
                column=numbers,
                sticky="nw",
                padx=(px(12), 0) if right_to_left() else (0, px(12)),
                pady=(px(4), 0),
            )
            Words(table, tr(text)).grid(row=n, column=words, sticky="ew", pady=px(3))

    def render_own_ai(self) -> None:
        """Step 1c: pick a model of an AI program that runs on this PC."""
        self._back(tr("Choose another AI"), lambda: self.choose_service(None))
        self._heading(tr(OWN_AI), tr("Nothing from your screen leaves this PC."))
        card = Panel(self.body, gap=16)
        self._numbered(
            card,
            (
                tr(
                    "Install Ollama or LM Studio and download a model that sees pictures, "
                    "for example gemma3:12b or qwen2.5vl:7b."
                ),
                tr(
                    "Set its context length to 16384 or more. With less it forgets half the "
                    "question."
                ),
                tr("Start it, then press Search."),
            ),
        )
        self.own_models: dict[str, tuple[str, str]] = {}
        self.own_choice = ttk.Combobox(card, state="disabled", font=kit.font())
        self.own_choice.pack(fill="x", pady=(px(16), 0))
        self.key_msg = Words(card, style="Card.Muted.TLabel")
        self.key_msg.pack(fill="x", pady=(px(8), px(16)))
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x")
        self.key_btn = button(
            row,
            tr("Use this model"),
            lambda: self.use_own_ai(self.own_models.get(self.own_choice.get())),
            "Primary",
        )
        self.key_btn.state(["disabled"])
        self.key_btn.pack(side="right")
        button(row, tr("Search"), self.search_own_ai).pack(side="right", padx=(0, px(8)))
        Words(
            self.body,
            tr(
                "Your own AI cannot listen. To talk to JARVIS, add a Gemini key as well: it then "
                "hears your voice and gets nothing else."
            ),
            "Muted.TLabel",
        ).pack(fill="x", pady=(0, px(24)))
        self.search_own_ai()

    def search_own_ai(self) -> None:
        self.key_msg.config(text=tr("Looking for an AI program on this PC…"), foreground=MUTED)

        def done(r: Any) -> None:
            if self._key_service != LOCAL:
                return
            found = [] if isinstance(r, Exception) else r
            self.own_models = {
                f"{model}  ({program})": (url, model)
                for program, url, models in found
                for model in models
            }
            names = list(self.own_models)
            self.own_choice.config(values=names, state="readonly" if names else "disabled")
            self.key_btn.state(["!disabled"] if names else ["disabled"])
            if names:
                self.own_choice.current(0)
                self.key_msg.config(text=tr("{n} found.", n=len(names)), foreground=MUTED)
            else:
                self.key_msg.config(
                    text=tr(
                        "Nothing found. Is the program running, with a model downloaded? "
                        "In LM Studio, also start its server."
                    ),
                    foreground=RED_TEXT,
                )

        self.in_background(self.c.find_local_ai, done)

    def use_own_ai(self, choice: tuple[str, str] | None) -> None:
        problem = self.c.set_local_ai(choice)
        if problem:
            self.key_msg.config(text=said(problem), foreground=RED_TEXT)
        elif choice:
            self.close_ai()
        else:
            self.render(force=True)

    def _paid_model(self, service: str) -> str:
        """The model that is asked with this key."""
        if service == OTHER:
            return (self.c.settings.other_ai or ("", ""))[1]
        return str(getattr(self.c.settings, PAID_MODELS[service].lower()))

    def _field(self, card: ttk.Frame, label: str, widget: tk.Widget) -> None:
        ttk.Label(card, text=label, style="Card.Name.TLabel").pack(anchor="w")
        widget.pack(fill="x", pady=(px(6), px(16)))

    def render_key_help(self, service: str) -> None:
        """Step 1b: how to get this key, and where to paste it."""
        help_ = KEY_HELP[service]
        known = service in self.c.saved_services()
        self._back(tr("Choose another AI"), lambda: self.choose_service(None))
        if service == OTHER:
            self._heading(tr(help_.title), tr(help_.summary))
        elif help_.paid:
            self._heading(tr("Use your own {name} key", name=help_.title))
        else:
            self._heading(tr("Get a free {name} key", name=help_.title))
        card = Panel(self.body, gap=16)
        self._numbered(card, help_.steps)
        links = ttk.Frame(card, style="Card.TFrame")
        links.pack(fill="x", pady=(px(16), px(20)))
        for name, url in help_.links:
            button(links, tr(name), _open(url)).pack(side="left", padx=(0, px(8)))
        self.model_ids: dict[str, str] = {}
        if help_.models:
            now = self._paid_model(service)
            self.model_ids = {f"{m}  ({tr(what)})": m for m, what in help_.models}
            if now not in self.model_ids.values():  # from the settings file
                self.model_ids[now] = now
            names = list(self.model_ids)
            self.model_box = ttk.Combobox(card, state="readonly", values=names, font=kit.font())
            self.model_box.current(list(self.model_ids.values()).index(now))
            self._field(card, tr("Model"), self.model_box)
        elif service == OTHER:
            self.address_box = ttk.Combobox(card, values=OTHER_ADDRESSES, font=kit.font())
            self.address_box.set((self.c.settings.other_ai or ("", ""))[0])
            self._field(card, tr("Address"), self.address_box)
        ttk.Label(card, text=tr("Your key"), style="Card.Name.TLabel").pack(anchor="w")
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x", pady=(px(6), 0))
        if service == OTHER:
            self.key_btn = button(row, tr("Search"), self.search_models)
        else:
            text = tr("Save") if help_.paid else tr("Save key")
            self.key_btn = button(row, text, self.save_key, "Primary")
        self.key_btn.pack(side="right", padx=(px(8), 0), fill="y")
        self.key_entry = ttk.Entry(row, show="•", font=kit.font())
        self.key_entry.pack(side="left", fill="x", expand=True)
        press = self.search_models if service == OTHER else self.save_key
        self.key_entry.bind("<Return>", lambda _e: press())
        self.key_entry.focus_set()
        if service == OTHER:
            line = ttk.Frame(card, style="Card.TFrame")
            ttk.Label(card, text=tr("Model"), style="Card.Name.TLabel").pack(
                anchor="w", pady=(px(16), 0)
            )
            line.pack(fill="x", pady=(px(6), 0))
            self.save_btn = button(line, tr("Save"), self.save_other, "Primary")
            self.save_btn.pack(side="right", padx=(px(8), 0), fill="y")
            self.model_box = ttk.Combobox(line, font=kit.font())
            self.model_box.set(self._paid_model(service))
            self.model_box.pack(side="left", fill="x", expand=True)
        self.key_msg = Words(card, style="Card.Muted.TLabel")
        self.key_msg.pack(fill="x", pady=(px(8), 0))
        if known and help_.paid:
            self.key_msg.config(text=tr("A key is saved. Leave its field empty to keep it."))
        Words(
            self.body,
            tr(help_.note)
            + " "
            + (
                tr("The key itself stays in Windows Credential Manager on this PC.")
                if sys.platform == "win32"
                else tr("The key itself stays in the Keychain of this Mac.")
                if _MAC
                else tr("The key itself stays in the password store of this PC.")
            ),
            "Muted.TLabel",
        ).pack(fill="x", pady=(0, px(24)))

    def render_pairing(self) -> None:
        """All there is after the installation: scan, and the phone shows the PC."""
        camera = bool(self.c.settings.relay)  # a web address, so no app is needed
        words, code = self._columns(11, 9)
        name = ttk.Frame(words)
        name.pack(anchor="w", pady=(px(4), px(20)))
        ttk.Label(name, image=kit.photo(self.root, kit.mark, 24)).pack(side="left")
        ttk.Label(name, text="JARVIS", style="Name.TLabel", font=kit.font(12, True)).pack(
            side="left", padx=px(10)
        )
        self.language_box = self._language_box(name)
        self.language_box.pack(side="left", padx=(px(16), 0))
        WaterBall(words, 132, self.c.live_status, on=BG).pack(anchor="w", pady=(0, px(16)))
        title = tr("Scan this with your phone's camera") if camera else tr("Connect your phone")
        Words(words, title, "Title.TLabel").pack(fill="x")
        Words(
            words,
            tr(
                "Then you see and control this PC from your phone. Only a phone that scanned the "
                "code can do that, and nobody in between can read what they say."
            ),
            "Text.TLabel",
        ).pack(fill="x", pady=(px(10), px(24)))
        if camera:
            # Not the APK: Android warns about every file from outside its store.
            keep = tr("The phone then shows how to keep it as an app")
            Words(words, keep, "Muted.TLabel").pack(fill="x", pady=(0, px(8)))
        if self.can_talk:
            row = ttk.Frame(words)
            row.pack(anchor="w")
            ttk.Label(
                row, text=tr("No phone? Talk to this PC directly"), style="Muted.TLabel"
            ).pack(side="left")
            button(row, tr("Use this PC"), self.use_without_phone, "Page").pack(side="left")
        card = Panel(code, padding=28)
        self.qr = QrPanel(card, explain=not camera)
        self.qr.frame.pack(fill="x", pady=(px(8), 0))
        button(card, tr("New code"), self.pair).pack(pady=(px(16), px(4)))
        self.pair()

    def _section(self, title: str, parent: tk.Misc | None = None) -> ttk.Frame:
        head = ttk.Frame(parent or self.body, height=px(32))  # the same with and without a button
        head.pack_propagate(False)
        head.pack(fill="x", pady=(0, px(4)))
        ttk.Label(head, text=title, style="Name.TLabel").pack(side="left")
        return head

    # --- home ------------------------------------------------------------------------
    def render_home(self) -> None:
        now = Panel(self.body)
        ball = WaterBall(now, 146, self.c.live_status)
        ball.pack(side="left", padx=(0, px(24)))
        words = ttk.Frame(now, style="Card.TFrame")
        words.pack(side="left", fill="x", expand=True)
        title = ttk.Label(words, style="Card.Title.TLabel")
        title.pack(anchor="w")
        sentence = Words(words)
        sentence.pack(fill="x", pady=(px(4), 0))
        reach = Words(words, style="Card.Muted.TLabel")
        reach.pack(fill="x", pady=(px(12), 0))
        if self.full_access:
            text = tr("Full access is on: JARVIS does what you say without asking.")
            sign = Words(words, text, "Card.Muted.TLabel")
            sign.config(foreground=AMBER)
            sign.pack(fill="x", pady=(px(12), 0))
        self.resume_btn = button(now, tr("Resume"), self.resume, "Primary")
        if self.can_talk:
            ball.configure(cursor="hand2")
            ball.bind("<ButtonRelease-1>", lambda _e: self.press_talk())
        if self.can_talk or self.devices:
            self._talk_button(now, words)

        def refresh() -> None:
            label, _colour, text = self._state()
            title.config(text=label)
            sentence.config(text=text)
            reach.config(text=self.connection() if self.devices else "")
            stopped = self.status is not None and self.status.get("state") == "stopped"
            if stopped and not self.resume_btn.winfo_manager():
                self.resume_btn.pack(side="right", padx=(px(16), 0), before=words)
            elif not stopped and self.resume_btn.winfo_manager():
                self.resume_btn.pack_forget()

        self.live.append(refresh)
        self._permissions()

        left, right = self._columns(13, 8)
        self._section(tr("Recent tasks"), left)
        self._recent(left)

        head = self._section(tr("Devices"), right)
        devices = Rows(right)
        for d in self.devices[:4]:
            devices.row(str(d.get("name") or tr("Phone")))
        if not self.devices:
            devices.row(tr("No phone yet"))
        connect = tr("Add") if self.devices else tr("Connect")
        button(head, connect, self.show_code, "Page").pack(side="right")
        head = self._section(tr("Talking and AI"), right)
        on = self.c.has_ai()
        side = Rows(right).row(self._ai_names())
        if on:
            button(head, tr("Change"), self.open_ai, "Page").pack(side="right")
        else:
            button(side, tr("Turn on"), self.open_ai, "Primary").pack()

    @property
    def can_talk(self) -> bool:
        return self.c.settings.pc_voice and DESKTOP

    def press_talk(self) -> None:
        """Without an AI there is nothing that could understand: first the key."""
        if self.c.has_ai():
            self.toggle_talk()
        else:
            self.open_ai()

    # --- handover ----------------------------------------------------------------------
    @property
    def handed_to(self) -> str | None:
        """The phone that alone uses JARVIS now."""
        phone = (self.status or {}).get("handed_to")
        return str(phone["device_id"]) if phone else None

    @property
    def full_access(self) -> bool:
        return self.c.settings.full_access

    def press_handover(self) -> None:
        """With one phone there is nothing to choose."""
        if len(self.devices) == 1:
            self.hand_over(str(self.devices[0]["device_id"]))
        else:
            self.go("devices")

    def hand_over(self, device_id: str | None) -> None:
        if device_id is not None:
            self.talk.end()
            self.talk.forget()

        def done(ok: Any) -> None:
            if isinstance(ok, OSError):
                self._explain(tr("The setting could not be saved. Is the disk full?"))
            elif ok is not True:
                self._explain(tr("The setting could not be changed. Try again."))
            self.poll_once()

        self.in_background(lambda: self.c.hand_over(device_id), done)

    def take_back(self) -> None:
        self.hand_over(None)

    @staticmethod
    def _beside(text: str) -> str:
        """With room to the picture next to it."""
        return f"{text} " if right_to_left() else f" {text}"

    def _talk_button(self, parent: ttk.Frame, words: ttk.Frame) -> None:
        place = ttk.Frame(parent, style="Card.TFrame")
        place.pack(side="right", padx=(px(16), 0), before=words)
        talk = None
        if self.handed_to is not None:
            button(place, tr("Take back"), self.take_back, "Primary").pack(fill="x")
        elif self.can_talk:
            talk = button(
                place,
                self._beside(tr("Talk")),
                self.press_talk,
                "Primary",
                image=kit.photo(self.root, kit.icon, "ai", kit.ON_PRIMARY, 16),
                compound=kit.start(),
            )
            talk.pack(fill="x")
        if self.handed_to is None and self.devices:
            button(place, tr("Handover"), self.press_handover).pack(fill="x", pady=(px(8), 0))
        if talk is not None and self.talk_keys is not None:
            keys = ttk.Frame(place, style="Card.TFrame")
            keys.pack(pady=(px(8), 0))
            kit.keep_order(keys)
            for key in TALK_KEYS:
                ttk.Label(keys, text=_SIGNS.get(key, key), style="Card.Key.TLabel").pack(
                    side="left", padx=px(2)
                )

        def refresh() -> None:
            if talk is not None:
                talk.config(text=self._beside(tr("End") if self.talk.on else tr("Talk")))
            stopped = self.status is not None and self.status.get("state") == "stopped"
            if stopped and place.winfo_manager():
                place.pack_forget()
            elif not stopped and not place.winfo_manager():
                place.pack(side="right", padx=(px(16), 0), before=words)

        self.live.append(refresh)

    def _recent(self, parent: tk.Misc) -> None:
        """The last tasks. Only this part changes when one is added or ends."""
        place = ttk.Frame(parent)
        place.pack(fill="x")
        shown: list[Any] = [None]

        def refresh() -> None:
            tasks = [
                (
                    " ".join(str(t.get("instruction", "")).split())[:100],
                    str(t.get("state")),
                    when_text(str(t.get("created_at", "")), datetime.now()),
                )
                for t in self.tasks[:5]
            ]
            if tasks == shown[0]:
                return
            shown[0] = tasks
            for old in place.winfo_children():
                old.destroy()
            if not tasks:
                example = tr("Say or type one on your phone, for example: open the calculator.")
                if self.can_talk:
                    example = tr("Press Talk and say, for example: open the calculator.")
                if not self.c.has_ai():
                    example = tr("Turn on talking and AI, then give JARVIS a task on your phone.")
                Words(Panel(place), f"{tr('Nothing yet.')} {example}").pack(fill="x")
                return
            rows = Rows(place)
            for text, state, when in tasks:
                words, colour = task_view(state)
                side = rows.row(text, when)
                ttk.Label(side, text=words, style="Card.Muted.TLabel", foreground=colour).pack()

        self.live.append(refresh)

    # --- devices ---------------------------------------------------------------------
    def render_devices(self) -> None:
        about = tr("These can see and control this PC. Remove one that you lost.")
        if not self.devices:
            about = tr("A phone, a tablet or another computer can see and control this PC.")
        self._heading(tr("Devices"), about)
        if self.devices:
            Words(
                self.body,
                tr(
                    "Handover: only that phone talks to JARVIS and controls this PC, until you "
                    "press Take back. Then this PC listens with its own microphone again."
                ),
                "Muted.TLabel",
            ).pack(fill="x", pady=(0, px(16)))
        devices = Rows(self.body) if self.devices else None
        for d in self.devices:
            device_id, name = str(d["device_id"]), str(d.get("name") or tr("Phone"))
            assert devices is not None
            alone = self.handed_to == device_id
            text = tr("Only this one uses JARVIS now") if alone else ""
            side = devices.row(name, text)
            remove = partial(self.revoke, device_id, name)
            button(side, tr("Remove"), remove, "Ghost").pack(side="right", padx=(px(8), 0))
            if alone:
                button(side, tr("Take back"), self.take_back, "Primary").pack(side="right")
            else:
                hand = partial(self.hand_over, device_id)
                button(side, tr("Handover"), hand).pack(side="right")
        card = Panel(self.body)
        if self._adding:
            self.qr = QrPanel(card, explain=False)
            self.qr.frame.pack(side="right", padx=(px(24), px(12)))
        words = ttk.Frame(card, style="Card.TFrame")
        words.pack(side="left", fill="x", expand=True, anchor="n")
        ttk.Label(words, text=tr("Add another device"), style="Card.Head.TLabel").pack(anchor="w")
        Words(
            words,
            tr(
                "Scan the QR code with the camera of a phone, a tablet or another computer. "
                "Whoever scans it can control this PC, so show it only to people you trust."
            ),
        ).pack(fill="x", pady=(px(6), px(16)))
        row = ttk.Frame(words, style="Card.TFrame")
        row.pack(anchor="w")
        if self._adding:
            button(row, tr("New code"), self.pair).pack(side="left")
            button(row, tr("Close"), partial(self.go, "devices"), "Ghost").pack(
                side="left", padx=px(8)
            )
            self.pair()
        else:
            button(row, tr("Show the QR code"), self.show_code, "Primary").pack(side="left")

    def show_code(self) -> None:
        """The page with the devices, with a code for one more."""
        self.tab, self._adding = "devices", True
        self.render(force=True)

    # --- settings --------------------------------------------------------------------
    def _switch(
        self, rows: Rows, title: str, text: str, on: bool, command: Callable[[], object]
    ) -> tk.BooleanVar:
        value = tk.BooleanVar(value=on)

        def switched() -> None:
            try:
                command()
            except OSError:
                log.exception("a setting could not be saved")
                value.set(not value.get())
                self._explain(tr("The setting could not be saved. Is the disk full?"))

        ttk.Checkbutton(
            rows.row(title, text),
            text=title,
            style="Switch.TCheckbutton",
            variable=value,
            command=switched,
            cursor="hand2",
        ).pack()
        return value

    def _language_box(self, parent: tk.Misc) -> ttk.Combobox:
        tags, names = ("", *OWN_NAMES), (tr("Automatic"), *OWN_NAMES.values())

        def chose(n: int) -> None:
            if tags[n] != self.c.settings.language:
                self.use_language(tags[n])

        return kit.choice(parent, names, tags.index(self.c.settings.language), chose)

    def _language_row(self) -> None:
        rows = Rows(self.body)
        text = tr("What JARVIS listens for, answers in and shows here. Automatic: any language")
        self.language_box = self._language_box(rows.row(tr("Language"), text))
        self.language_box.pack()
        tag = self.c.settings.language
        if not tag or not self.can_talk:
            return

        def done(there: Any) -> None:
            if there is not False or not rows.winfo_exists():
                return
            side = rows.row(
                tr("Windows has no voice for this language yet"),
                tr("Answers are shown here but not read aloud. Your phone has its own voice"),
            )
            if sys.platform == "win32":
                button(side, tr("Add a voice"), _open(VOICE_SETTINGS)).pack()

        self.in_background(lambda: self.c.has_voice(tag), done)

    def use_language(self, tag: str) -> None:
        """All words of the window change, and for Arabic its sides."""
        try:
            self.c.set_language(tag)
        except OSError:
            log.exception("the language could not be saved")
            self._explain(tr("The setting could not be saved. Is the disk full?"))
        kit.letters(self.root)
        self.side.destroy()
        self.sheet.pack_forget()
        self.side = self._menu(self.root)
        self._place_sheet()
        self.render(force=True)

    def render_settings(self) -> None:
        self._heading(tr("Settings"))
        self._section(tr("Language"))
        self._language_row()
        self._section(tr("Safety"))
        rows = Rows(self.body)
        self.full_on = self._switch(
            rows,
            tr("Full access"),
            tr("JARVIS does everything you ask without asking for your OK. STOP always works"),
            self.full_access,
            self.toggle_full_access,
        )
        self.ask_each = self._switch(
            rows,
            tr("Ask before every click"),
            tr("Not used with full access")
            if self.full_access
            else tr(
                "Off: what you say is done at once. JARVIS asks only before it sends, pays or "
                "deletes"
            ),
            self.c.settings.ai_click_approval == "always",
            self.toggle_ask_each,
        )
        if DESKTOP:
            self._section(tr("Talking on this PC"))
            rows = Rows(self.body)
            self.pc_voice_on = self._switch(
                rows,
                tr("Talk with the microphone of this PC"),
                tr(
                    "The Talk button, and {keys} in any program. The microphone is on only after "
                    "you press one of them",
                    keys="+".join(TALK_KEYS),
                ),
                self.c.settings.pc_voice,
                self.toggle_pc_voice,
            )
            self.speak_on = self._switch(
                rows,
                tr("Say the answers aloud"),
                tr("In languages that Windows has a voice for. The words show in any case"),
                self.c.settings.speak,
                self.toggle_speak,
            )
        self._section(tr("From your phone"))
        rows = Rows(self.body)
        rows.row(tr("Connection"), self.connection())
        reach = rows.text
        assert reach is not None

        def refresh() -> None:
            reach.config(text=self.connection())

        self.live.append(refresh)
        if self.c.settings.relay:
            self.direct_on = self._switch(
                rows,
                tr("Direct on the same Wi-Fi"),
                tr("Works without internet. Windows asks once to allow it")
                if sys.platform == "win32"
                else tr("Works without internet. macOS may ask once to allow it")
                if _MAC
                else tr("Works without internet. A firewall on this PC has to allow it"),
                self.c.settings.direct,
                self.toggle_direct,
            )
        self._section(tr("JARVIS on this PC"))
        rows = Rows(self.body)
        if DESKTOP:
            self.island_on = self._switch(
                rows,
                tr("Water ball"),
                tr("Shows at the top of the screen when JARVIS listens or works"),
                self.c.settings.island,
                self.toggle_island,
            )
        if sign_in.program():
            self.sign_in_on = self._switch(
                rows,
                tr("Start with this PC"),
                tr("JARVIS is ready as soon as you sign in"),
                sign_in.is_on(),
                self.toggle_sign_in,
            )
        rows.row(tr("Version"), __version__)
        if self.updates.how == "installed":
            self.auto_update_on = self._switch(
                rows,
                tr("Install small updates by itself"),
                tr("While nobody uses JARVIS. For bigger ones an Update button appears"),
                self.c.settings.auto_update,
                self.toggle_auto_update,
            )
        side = rows.row(
            tr("Report a bad answer"),
            tr("Harmful, offensive or wrong. Everyone can read reports: leave out private things"),
        )
        self.report_btn = button(side, tr("Report"), _open(REPORT_URL))
        self.report_btn.pack()
        side = rows.row(
            tr("Quit JARVIS"), tr("Your phone cannot use this PC until you start it again")
        )
        button(side, tr("Quit"), self.quit, "Danger").pack()

    def _ai_names(self) -> str:
        names = [
            self._paid_model(s) if s == OTHER else KEY_HELP[s].title
            for s in self.c.saved_services()
        ]
        if self.c.settings.local_ai:
            names.insert(0, self.c.settings.local_ai[1])
        return ", ".join(names) or tr("Off")

    def _state(self) -> tuple[str, str, str]:
        if not self.status_loaded:
            return tr("Starting"), MUTED, tr("One moment…")
        return status_view(self.status, bool(self.devices), self.can_talk)

    def update_dynamic(self) -> None:
        label, colour, _sentence = self._state()
        self.state_lbl.config(text=label)
        self.state_dot.config(image=kit.photo(self.root, kit.dot, colour))
        self._show_update()
        for refresh in self.live:
            refresh()
        if self.qr is not None:
            self.qr.tick()

    # --- new versions --------------------------------------------------------------
    def watch_updates(self) -> None:
        """Not from the source and not from the Store, which updates by itself."""
        if self.updates.how not in ("source", "store"):
            threading.Thread(target=self.updates.watch, name="updates", daemon=True).start()

    def _show_update(self) -> None:
        found = self.updates.found
        if found is None:
            self.update_btn.pack_forget()
            return
        if self.updates.busy:
            self.update_btn.config(text=tr("Downloading…"), state="disabled")
        else:
            text = tr("Update to {version}", version=found.version)
            self.update_btn.config(text=text, state="normal")
        if not self.update_btn.winfo_manager():
            self.update_btn.pack(
                side="bottom", fill="x", padx=px(12), pady=(0, px(16)), after=self._above_state
            )

    def update_jarvis(self) -> None:
        found = self.updates.found
        if found is None or self.updates.busy:
            return
        if self.updates.how != "installed":  # a folder that somebody unpacked themselves
            package.open_page(RELEASES_URL)
            return
        if not self.sure(
            tr("Update JARVIS to {version}?", version=found.version),
            tr(
                "JARVIS closes, installs the new version and opens again. That takes about a "
                "minute. Your phones, keys and settings stay."
            ),
            tr("Update"),
            "Primary",
        ):
            return

        def work() -> str | None:
            try:
                self.updates.install()
            except UpdateError as e:
                return str(e)
            return None

        def done(problem: Any) -> None:
            self._show_update()
            if isinstance(problem, Exception):
                problem = "The update was not installed."
            if problem and self.sure(
                tr("JARVIS was not updated"),
                said(str(problem)),
                tr("Open the download page"),
                "Primary",
            ):
                package.open_page(RELEASES_URL)

        self.in_background(work, done)
        self.update_btn.config(text=tr("Downloading…"), state="disabled")

    def toggle_auto_update(self) -> None:
        self.c.set_auto_update(not self.c.settings.auto_update)

    # --- actions -----------------------------------------------------------------
    def save_key(self) -> None:
        key, page = self.key_entry.get(), self._key_service
        model = self.model_ids[self.model_box.get()] if self.model_ids else None
        self._check_key(self.key_btn, lambda: self.c.save_api_key(key, page, model))

    def save_other(self) -> None:
        url, key, model = self.address_box.get(), self.key_entry.get(), self.model_box.get()
        self._check_key(self.save_btn, lambda: self.c.save_other_ai(url, key, model))

    def search_models(self) -> None:
        """Ask the service at this address which models the key can use."""
        url, key, page = self.address_box.get(), self.key_entry.get(), self._key_service
        box, btn, message = self.model_box, self.key_btn, self.key_msg
        btn.state(["disabled"])
        message.config(text=tr("Checking the key…"), foreground=MUTED)

        def done(r: Any) -> None:
            if self._key_service != page or not box.winfo_exists():
                return
            btn.state(["!disabled"])
            if isinstance(r, Exception):
                message.config(text=said(str(r)), foreground=RED_TEXT)
                return
            box.config(values=r)
            if r and box.get() not in r:
                box.set(r[0])
            text = tr("{n} found.", n=len(r)) if r else tr("Type the name of the model.")
            message.config(text=text, foreground=MUTED)

        self.in_background(lambda: self.c.other_models(url, key), done)

    def _check_key(self, pressed: ttk.Button, work: Callable[[], str | None]) -> None:
        if self._key_busy:
            text = tr("Still checking the other key. Try again in a moment.")
            self.key_msg.config(text=text, foreground=MUTED)
            return
        self._key_busy = True
        pressed.state(["disabled"])
        self.key_msg.config(text=tr("Checking the key…"), foreground=MUTED)
        page = self._key_service

        def done(r: Any) -> None:
            self._key_busy = False
            problem = tr("Something went wrong. Try again.") if isinstance(r, Exception) else r
            if page is None or self._key_service != page:  # the user went elsewhere
                if self._key_service is None:  # else a key may be half typed there
                    self.render(force=True)
                return
            if problem:
                pressed.state(["!disabled"])
                self.key_msg.config(text=said(problem), foreground=RED_TEXT)
                return
            self.close_ai()

        self.in_background(work, done)

    def remove_key(self, service: str) -> None:
        name = tr(KEY_HELP[service].title)
        if not self.sure(
            tr("Remove the {name} key?", name=name), tr("It is deleted from this PC."), tr("Remove")
        ):
            return
        problem = self.c.remove_api_key(service)
        self.render(force=True)
        if problem:
            self.key_msg.config(text=said(problem), foreground=RED_TEXT)

    def connection(self) -> str:
        link = self.c.link
        if link is None:
            return tr("Not connected")
        return connection_text(bool(link.relay), link.relay_online, link.direct_online)

    def toggle_direct(self) -> None:
        self._want_direct = bool(self.direct_on.get())

        def work() -> None:
            with self._direct_lock:  # a second click may come while the first is at work
                if self._want_direct != self.c.settings.direct:
                    self.c.set_direct(self._want_direct)

        def done(r: Any) -> None:
            if isinstance(r, Exception):
                self.direct_on.set(self.c.settings.direct)
                self._explain(tr("The setting could not be changed. Try again."))
            self.update_dynamic()

        self.in_background(work, done)

    def pair(self) -> None:
        target = self.qr
        if target is None:
            return
        if self.c.link is not None and not self.c.link.online:
            self._wait_for_link(target)
            return
        self._offline_since = None

        def done(result: Any) -> None:
            with contextlib.suppress(tk.TclError):  # panel closed meanwhile
                if isinstance(result, Exception):
                    target.clear(tr("Could not create a code. Try again."))
                    return
                self._known_devices = {str(d["device_id"]) for d in self.devices}
                target.show(result)

        self.in_background(self.c.start_pairing, done)

    def _wait_for_link(self, target: QrPanel) -> None:
        now = time.monotonic()
        if self._offline_since is None:
            self._offline_since = now
        if now - self._offline_since < OFFLINE_S:
            target.clear(tr("Connecting…"))
        elif not target.way_out.winfo_manager():
            reason = tr(
                "No connection to the service that connects phones. Check the internet, "
                "or a VPN or firewall on this PC."
            )
            if self.c.settings.relay and not self.c.settings.direct:
                target.offer(reason, tr("Use the same Wi-Fi instead"), self.use_same_wifi)
            else:
                target.clear(reason)
        self.root.after(1000, lambda: self.pair() if target.waiting() else None)

    def use_same_wifi(self) -> None:
        """Without internet, or where the network blocks the relay."""
        target = self.qr
        if target is not None:
            target.offer(tr("Connecting…"))
            target.way_out.pack_forget()
        self._offline_since = None

        def done(r: Any) -> None:
            if isinstance(r, Exception):
                self._explain(tr("The setting could not be changed. Try again."))

        self.in_background(lambda: self.c.set_direct(True), done)

    def sure(self, title: str, text: str, action: str, style: str = "Danger") -> bool:
        """Asks before something is removed, ended or installed."""
        return kit.ask(self.root, title, text, ((tr("Cancel"), ""), (action, style))) == 1

    def stop(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                kit.ask(
                    self.root,
                    tr("JARVIS could not be stopped"),
                    tr("Press Ctrl+Alt+Shift+S, or quit JARVIS in the settings."),
                )

        self.in_background(self.c.stop, done)

    def resume(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                kit.ask(self.root, tr("Could not resume yet"), tr("Try again in a moment."))

        self.in_background(self.c.resume, done)

    def revoke(self, device_id: str, name: str) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                text = tr("If it is still in the list, it can still control this PC. Try again.")
                kit.ask(self.root, tr("{name} was not removed", name=name), text)
            self.poll_once()

        if self.sure(
            tr("Remove {name}?", name=name), tr("It can no longer control this PC."), tr("Remove")
        ):
            self.in_background(lambda: self.c.revoke(device_id), done)

    # --- periodic refresh ------------------------------------------------------------
    def poll_once(self, then: Callable[[], object] | None = None) -> None:
        def work() -> tuple[Any, Any, Any]:
            return self.c.status(), self.c.devices(), self.c.tasks()

        def show(result: Any) -> None:
            if self.server_failed() and not self._failure_shown:
                self._failure_shown = True
                kit.ask(
                    self.root,
                    tr("JARVIS's background service stopped"),
                    tr(
                        "Another copy may be running, or port {port} is used by another program."
                        "\n\nRestart the PC, then open JARVIS again.",
                        port=self.c.settings.port,
                    ),
                )
            if isinstance(result, Exception):
                self.status, self.status_loaded = None, True
                self.devices_loaded = True  # show setup/offline rather than "Starting" forever
            else:
                self.status, devices, self.tasks = result
                self.status_loaded = True
                self.on_devices(devices)
            self.render()

        def done(result: Any) -> None:
            if self.is_open or self.talk.on or self.c.in_use():
                self.updates.used()
            self.safely(lambda: show(result))
            if then is not None:
                then()

        self.in_background(work, done)

    def poll(self) -> None:
        self.poll_once(lambda: self.root.after(2000, self.poll))

    def on_devices(self, devices: list[dict[str, Any]]) -> None:
        ids = {str(d["device_id"]) for d in devices}
        if self._known_devices is not None and ids - self._known_devices:
            # A phone paired while a QR code was showing. The first one shows the PC now,
            # which says more than a message here.
            another = bool(self._known_devices)
            self._known_devices = None
            self._adding = False
            if another:
                kit.ask(self.root, tr("Device paired"), tr("You can now use JARVIS from it."))
        self.devices = devices
        self.devices_loaded = True

    def quit(self) -> None:
        text = tr("Your phone cannot use this PC until you start JARVIS again.")
        if self.sure(tr("Quit JARVIS?"), text, tr("Quit")):
            self.shut_down()

    def shut_down(self) -> None:
        self.talk.end()
        if self.talk_keys is not None:
            self.talk_keys.close()
        self.stop_island()
        self.runtime.request_exit()
        self.root.after(300, self.root.destroy)

    def on_close(self) -> None:
        if self.has_ball:
            self.hide()  # the ball stays, and opens this window again
            return
        answer = kit.ask(
            self.root,
            tr("Keep JARVIS running?"),
            tr("In the background your phone can still use this PC."),
            ((tr("Quit JARVIS"), "Danger"), (tr("Keep running"), "Primary")),
        )
        if answer is None:
            return
        if answer == 1:
            self.root.iconify()
            return
        self.shut_down()


def end_when_told(window: JarvisWindow) -> None:
    """Signing out ends programs with a signal. On a Mac, Tk answers it by closing its windows
    at once, in the middle of whatever is being drawn, and can then hang for ever. JARVIS
    closes the way it does for a person. A second signal ends it on the spot."""
    if sys.platform == "win32":
        return

    def end(_kind: int, _frame: object) -> None:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGHUP, signal.SIG_DFL)
        window.root.after(0, window.shut_down)

    signal.signal(signal.SIGTERM, end)
    signal.signal(signal.SIGHUP, end)


Owner = Literal["ours", "other", "silent", "nobody"]


def _port_owner(settings: Settings) -> Owner:
    """Who answers at the port of JARVIS. "ours": JARVIS of this Windows account. "other":
    another program, or JARVIS of somebody else who is signed in at this PC."""
    try:
        with open_here(f"http://{settings.address}/v1/healthz", 2) as resp:
            said = json.loads(resp.read(1000))
        if not isinstance(said, dict) or said.get("app") != "JARVIS":
            return "other"
        # Only the one that this account started knows the token in its folder.
        return "ours" if AgentClient(settings, timeout_s=5).status()[0] == 200 else "other"
    except (urllib.error.HTTPError, http.client.HTTPException, ValueError):
        return "other"
    except FileNotFoundError:  # no token here: somebody else's
        return "other"
    except OSError as e:
        refused = isinstance(getattr(e, "reason", e), ConnectionRefusedError)
        return "nobody" if refused else "silent"


def _already_running(settings: Settings) -> bool:
    return _port_owner(settings) == "ours"


def _start(settings: Settings) -> Any:
    """The running parts of JARVIS; None if it runs already. When another program has the
    port, JARVIS takes a free one and keeps it: nobody has to know what a port is."""
    from jarvis_desktop.runtime import PortTakenError, Runtime, free_port

    moved = False
    for n in range(12):
        owner = _port_owner(settings)
        if owner == "ours":
            return None
        try:
            return Runtime(settings)
        except PortTakenError:
            # Opened twice in a row, the first one is still starting: it says nothing yet.
            starting = owner in ("silent", "nobody") and n < 10
            if starting and not (owner == "nobody" and n > 1):  # Windows may keep a port back
                time.sleep(1)
                continue
            if moved:
                raise
            moved = True
            port = free_port(settings.bind_host)
            log.warning("another program uses the port", extra={"fields": {"port": port}})
            write_setting(settings.data_dir, "JARVIS_PORT", str(port))
            settings = replace(settings, port=port)
    raise PortTakenError(f"port {settings.port} is taken")


class ShowRequest:  # pragma: no cover - Windows only
    """How a second start of JARVIS asks the running one to open its window."""

    _k: Any
    _event: Any

    def __init__(self, port: int) -> None:
        import ctypes
        from ctypes import wintypes

        if sys.platform != "win32":
            raise OSError("Windows only")
        self._k = ctypes.WinDLL("kernel32")
        self._k.CreateEventW.argtypes = (
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        )
        self._k.CreateEventW.restype = wintypes.HANDLE
        self._k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        self._event = self._k.CreateEventW(None, False, False, self._name(port))

    @staticmethod
    def _name(port: int) -> str:
        return f"Local\\JARVIS-show-{port}"  # "Local": this Windows session only

    @classmethod
    def send(cls, port: int) -> bool:
        """False: no window of JARVIS in this Windows session."""
        import ctypes
        from ctypes import wintypes

        if sys.platform != "win32":
            raise OSError("Windows only")
        k = ctypes.WinDLL("kernel32")
        k.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        k.OpenEventW.restype = wintypes.HANDLE
        k.SetEvent.argtypes = k.CloseHandle.argtypes = (wintypes.HANDLE,)
        may_set = 0x0002
        event = k.OpenEventW(may_set, False, cls._name(port))
        if not event:
            return False
        ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # any process may come forward
        k.SetEvent(event)
        k.CloseHandle(event)
        return True

    def asked(self) -> bool:
        return bool(self._k.WaitForSingleObject(self._event, 0) == 0)


class ShowSocket:
    """The same on Linux and on a Mac. In a folder that only this user can open."""

    def __init__(self, port: int) -> None:
        import socket

        self._address = self._place(port)
        self._address.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._address.unlink(missing_ok=True)  # of a JARVIS that crashed: the port was free
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)  # type: ignore[attr-defined,unused-ignore]
        self._socket.bind(str(self._address))
        self._socket.setblocking(False)

    @staticmethod
    def _place(port: int) -> Path:
        folder = os.environ.get("XDG_RUNTIME_DIR") or default_data_dir(os.environ)
        return Path(folder) / f"jarvis-show-{port}"

    @classmethod
    def send(cls, port: int) -> bool:
        """False: no window of JARVIS for this user."""
        import socket

        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:  # type: ignore[attr-defined,unused-ignore]
            try:
                s.sendto(b"show", str(cls._place(port)))
            except OSError:
                return False
        return True

    def asked(self) -> bool:
        found = False
        with contextlib.suppress(OSError):
            while self._socket.recv(16):
                found = True
        return found


def show_requests() -> type[ShowRequest] | type[ShowSocket]:
    return ShowRequest if sys.platform == "win32" else ShowSocket


def _show_running(port: int, quiet: bool) -> None:
    for _ in range(20):  # it may still be building its window
        if show_requests().send(port):
            return
        time.sleep(0.5)
    if quiet:
        return
    tk.Tk().withdraw()
    messagebox.showinfo(
        "JARVIS",
        f"JARVIS is already running on this PC, but in another {_SYSTEM} account or without "
        "its window.\n\nOnly one can run at a time. Quit that one first, then open JARVIS "
        "again.",
    )


def _admin_text() -> str:
    if sys.platform != "win32":
        return (
            "JARVIS was opened as root, and must not have that much power over your PC. Close "
            "this, then open JARVIS from the menu of your desktop."
        )
    from jarvis_desktop.tools import win32

    if win32.always_elevated():
        return (
            "This Windows account runs every program as administrator, and JARVIS must not "
            "have that much power over your PC.\n\nUse JARVIS in a normal Windows account, or "
            "search the Start menu for 'User Account Control', move the slider up and restart "
            "the PC."
        )
    return (
        "JARVIS was opened as administrator. Close this, then open JARVIS from the Start menu "
        "with a normal click."
    )


_SYSTEM = {"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux")


def open_sound_settings() -> None:
    if sys.platform == "win32":
        package.open_page(MICROPHONE_SETTINGS)
        return
    if sys.platform == "darwin":
        page = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
        package.start(["/usr/bin/open", page])
        return
    from jarvis_desktop.tools.linux_apps import sound_settings

    if command := sound_settings():
        package.start(command)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="JARVIS")
    parser.add_argument("--minimized", action="store_true", help="start minimized (at sign-in)")
    ns = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
    except ConfigError as e:
        tk.Tk().withdraw()
        messagebox.showerror("JARVIS", f"Settings problem: {e}")
        return 2
    _redirect_stdio(settings.data_dir)
    configure_logging(settings.log_level)

    from jarvis_desktop.runtime import AdminRefusedError, PortTakenError

    try:
        runtime = _start(settings)
        if runtime is None:
            _show_running(settings.port, ns.minimized)
            return 0
        settings = runtime.settings
    except PortTakenError:
        tk.Tk().withdraw()
        messagebox.showerror(
            "JARVIS",
            "Other programs use every connection that JARVIS can use on this PC.\n\n"
            "Restart the PC, then open JARVIS again.",
        )
        return 2
    except AdminRefusedError:
        if not ns.minimized:  # not again at every sign-in
            tk.Tk().withdraw()
            messagebox.showerror("JARVIS", _admin_text())
        return 2
    except ConfigError as e:  # it says itself what to do
        if not ns.minimized:
            tk.Tk().withdraw()
            messagebox.showerror("JARVIS", f"JARVIS cannot start here: {e}")
        return 2
    except Exception as e:  # database problem, ...
        log.exception("could not start the agent")
        tk.Tk().withdraw()
        messagebox.showerror(
            "JARVIS",
            f"JARVIS could not start ({type(e).__name__}: {e}).\n\n"
            f"Details are in {settings.data_dir / 'logs'}.",
        )
        return 2

    def serve() -> None:
        try:
            runtime.run()
        except BaseException as e:  # uvicorn calls sys.exit() if the port is taken
            log.exception("agent server stopped unexpectedly")
            failures.append(e)

    failures: list[BaseException] = []
    server = threading.Thread(target=serve, name="jarvis-server", daemon=True)
    server.start()

    root = tk.Tk(className="Jarvis")  # Linux finds the icon of the taskbar with it
    controller = Controller(settings, runtime)
    window = JarvisWindow(root, controller, runtime)
    end_when_told(window)  # after Tk, which has its own answer
    window.server_failed = lambda: bool(failures) or not server.is_alive()
    runtime.state.open_ai_setup = window.ai_wanted.set
    window.watch_ai_requests()
    window.watch_updates()
    ready = True
    if sys.platform == "darwin":
        from jarvis_desktop.tools import mac

        ready = all(mac.allowed())  # else the window says what is missing
        window.watch_permissions()
        root.createcommand("::tk::mac::ReopenApplication", window.show)  # its icon in the Dock
        root.createcommand("::tk::mac::Quit", window.shut_down)  # Command+Q means it
    if DESKTOP:
        window.watch_show_requests(show_requests()(settings.port).asked)
        window.start_talking()
        if ready and settings.island and (runtime.has_phones() or controller.has_ai()):
            window.hide()  # set up: only the water ball shows
    if ns.minimized and not window._hidden:
        root.iconify()
    root.mainloop()
    runtime.request_exit()
    server.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
