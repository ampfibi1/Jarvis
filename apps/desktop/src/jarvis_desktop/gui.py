"""The JARVIS window (JARVIS.exe): everything a non-technical user needs.

First run is a three-step setup:

1. Choose a free AI and add its key.
2. Connect (sets up Tailscale so the phone can reach this PC from anywhere).
3. Pair a phone by scanning a QR code.

After that only the water bar stays on the screen (island.py). Clicking it, or
starting JARVIS again, opens this window as a small dashboard: status, STOP /
Resume, paired phones (add or remove) and settings.

The agent runs in a background thread of this process; the window talks to it
through the loopback API (see controller.py). The GUI-free logic lives in
controller.py and in the small pure functions below, which are unit tested.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from jarvis_desktop import __version__
from jarvis_desktop import window_kit as kit
from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.controller import Controller, Pairing, qr_matrix
from jarvis_desktop.key_help import KEY_HELP
from jarvis_desktop.logging_setup import configure_logging
from jarvis_desktop.security.secrets import GEMINI
from jarvis_desktop.water_button import WaterButton
from jarvis_desktop.window_kit import (
    ACCENT,
    BG,
    BORDER_HI,
    CARD,
    GREEN,
    MUTED,
    RED_TEXT,
    TEXT,
    Panel,
    Rows,
    Scroller,
    Words,
    button,
    link,
    px,
)

log = logging.getLogger("jarvis_desktop")

LOCAL = "local"  # the page for the user's own AI, next to the key services
OWN_AI = "An AI on this PC"
RELEASES_URL = "https://github.com/ampfibi1/Jarvis/releases/latest"
TAILSCALE_URL = "https://tailscale.com/download"
TAILSCALE_PLAY_URL = "https://play.google.com/store/apps/details?id=com.tailscale.ipn"

STEP_TITLES = ("AI key", "Connect", "Phone")


def _redirect_stdio(data_dir: Path) -> None:
    """Windowed builds have no console: send output to a log file instead."""
    if sys.stderr is None or sys.stdout is None:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stream = open(logs / "jarvis-window.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def current_step(has_key: bool, connected: bool, has_phone: bool) -> int:
    """0, 1, 2 for the setup step to show; 3 when setup is complete."""
    if not has_key:
        return 0
    if not connected:
        return 1
    if not has_phone:
        return 2
    return 3


def next_step(has_key: bool, connected: bool, has_phone: bool) -> str:
    return (
        "Next: choose a free AI and add its key.",
        "Next: press Connect and follow the browser.",
        "Next: pair your phone by scanning the QR code.",
        "All set. Give JARVIS instructions from your phone.",
    )[current_step(has_key, connected, has_phone)]


def status_view(status: dict[str, Any] | None) -> tuple[str, str, str]:
    """(short label, colour, sentence) for the agent status."""
    if status is None:
        return "Offline", RED_TEXT, "JARVIS is not running. Close and reopen this window."
    if status.get("state") == "stopped":
        return "Stopped", RED_TEXT, "Nothing will run until you press Resume."
    # The agent keeps reporting the last task after it ends.
    task = status.get("active_task")
    if task and task.get("state") not in ("completed", "failed", "cancelled"):
        return "Working", ACCENT, "Doing a task from your phone. Press STOP to cancel it."
    return "Ready", GREEN, "Your phone can give instructions."


def countdown_text(seconds_left: float) -> str:
    left = max(0, int(seconds_left))
    return f"{left // 60}:{left % 60:02d}"


def _open(url: str) -> Callable[..., None]:
    def handler(*_args: Any) -> None:
        webbrowser.open(url)

    return handler


class QrPanel:
    """How to pair, the QR code, the one-time code and a countdown.

    Used by step 3 and 'Add another device'. Android phones use the app; every
    other device opens JARVIS in its browser, with a different QR code.
    """

    SIZE = 200

    def __init__(self, parent: tk.Misc) -> None:
        self.browser = False
        self.pairing: Pairing | None = None
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        track = ttk.Frame(self.frame, style="Track.TFrame", padding=px(3))
        track.pack(fill="x", pady=(0, px(16)))
        self.kind_buttons = {
            False: button(track, "Android phone", lambda: self.choose(False)),
            True: button(track, "iPhone, tablet or computer", lambda: self.choose(True)),
        }
        for column, b in enumerate(self.kind_buttons.values()):
            b.grid(row=0, column=column, sticky="ew")
            track.columnconfigure(column, weight=1, uniform="kind")
        self.steps = ttk.Frame(self.frame, style="Card.TFrame")
        self.steps.pack(fill="x")
        self.size = px(self.SIZE)
        tile = ttk.Frame(self.frame, style="Tile.TFrame", padding=px(12))
        tile.pack(pady=(px(16), px(12)))
        self.canvas = tk.Canvas(
            tile, width=self.size, height=self.size, bg="white", highlightthickness=0
        )
        self.canvas.pack()
        self.code_lbl = ttk.Label(self.frame, text="", style="Code.TLabel")
        self.code_lbl.pack()
        self.info_lbl = ttk.Label(self.frame, text="", style="Card.Muted.TLabel")
        self.info_lbl.pack(pady=(px(2), 0))
        self.choose(False)

    def choose(self, browser: bool) -> None:
        self.browser = browser
        for kind, b in self.kind_buttons.items():
            b.config(style="SegmentOn.TButton" if kind == browser else "Segment.TButton")
        self.refresh()

    def step_lines(self) -> tuple[tuple[str, str | None, str | None], ...]:
        """(text, link text, link) for each step."""
        if not self.browser:
            return (
                ("Install the JARVIS app", "Download APK", RELEASES_URL),
                ("Install Tailscale, same account as here", "Play Store", TAILSCALE_PLAY_URL),
                ("Open JARVIS there and tap Scan QR code", None, None),
            )
        address = self.pairing.browser_link if self.pairing else None
        page = address.split("/pair#")[0] if address else "the address shown here"
        return (
            ("Install Tailscale, same account as here", "Get it", TAILSCALE_URL),
            ("Scan this with its camera, or open this page there:", None, None),
            (page, None, None),
        )

    def show(self, pairing: Pairing) -> None:
        self.pairing = pairing
        self.refresh()
        self.tick()

    def refresh(self) -> None:
        for child in self.steps.winfo_children():
            child.destroy()
        for n, (text, link_text, url) in enumerate(self.step_lines(), 1):
            row = ttk.Frame(self.steps, style="Card.TFrame")
            row.pack(fill="x", pady=px(2))
            address = self.browser and n == 3
            number = ttk.Label(row, text="" if address else str(n), style="Card.Muted.TLabel")
            number.config(width=3)
            number.pack(side="left")
            style = "Card.Mono.TLabel" if address else "Card.Text.TLabel"
            ttk.Label(row, text=text, style=style).pack(side="left")
            if link_text and url:
                link(row, link_text, _open(url)).pack(side="left", padx=(px(8), 0))
        if self.pairing is not None:
            p = self.pairing
            self.draw((p.browser_link if self.browser else p.link) or "")

    def draw(self, text: str) -> None:
        self.canvas.delete("all")
        if not text:
            return
        m = qr_matrix(text)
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

    def tick(self) -> None:
        p = self.pairing
        if p is None:
            return
        left = p.expires_at - time.monotonic()
        if left <= 0:
            self.clear("This code expired. Press New code for another.")
        else:
            self.code_lbl.config(text=p.code)
            self.info_lbl.config(text=f"Works once, for {countdown_text(left)}")

    def clear(self, message: str = "") -> None:
        self.pairing = None
        self.canvas.delete("all")
        self.code_lbl.config(text="")
        self.info_lbl.config(text=message)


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
        self.pair_window: tk.Toplevel | None = None
        self.pair_qr: QrPanel | None = None
        self._known_devices: set[str] | None = None
        self._editing_step: int | None = None  # user went back to change a done step
        self.connect_busy = False
        self.connect_msg = ""
        self.server_failed: Callable[[], bool] = lambda: False
        self._failure_shown = False
        # Does Tailscale Serve really forward to JARVIS? None until checked.
        self.remote_ok: bool | None = None
        self._key_service: str | None = None  # whose instructions are open
        self._key_busy = False
        self._remote_checked_at = 0.0

        self.island: Any = None
        self._hidden = False  # only the water bar is on the screen

        root.title("JARVIS")
        root.configure(bg=BG)
        kit.setup(root)
        room = root.winfo_screenheight() - px(80)
        root.geometry(f"{px(560)}x{min(px(760), room)}")
        root.minsize(px(500), min(px(560), room))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._set_icon()
        kit.dark_frame(root)

        header = ttk.Frame(root)
        header.pack(fill="x", padx=px(24), pady=(px(16), px(20)))
        ttk.Label(header, image=kit.photo(root, kit.mark, 22)).pack(side="left")
        ttk.Label(header, text="JARVIS", style="Name.TLabel", font=kit.font(12, True)).pack(
            side="left", padx=(px(10), px(8))
        )
        ttk.Label(header, text=__version__, style="Muted.TLabel").pack(side="left", pady=(px(3), 0))
        self.state_lbl = ttk.Label(header, text="Starting", style="Text.TLabel")
        self.state_lbl.pack(side="right")
        self.state_dot = ttk.Label(header)
        self.state_dot.pack(side="right", padx=(0, px(8)))

        footer = ttk.Frame(root)
        footer.pack(side="bottom", pady=(px(8), px(14)))
        ttk.Label(footer, text="Emergency stop on the keyboard", style="Muted.TLabel").pack(
            side="left", padx=(0, px(8))
        )
        for key in ("Ctrl", "Alt", "Shift", "S"):
            ttk.Label(footer, text=key, style="Key.TLabel").pack(side="left", padx=px(2))
        self.body = Scroller(root)

        self.render()
        self.root.after(300, self.poll)

    # --- helpers -----------------------------------------------------------------
    def _set_icon(self) -> None:
        icon = Path(__file__).with_name("assets") / "jarvis.png"
        try:
            self._icon = tk.PhotoImage(file=str(icon))
            self.root.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            log.debug("window icon not available")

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
    def connected(self) -> bool:
        """The phone can reach this PC: address known and Serve forwarding to JARVIS."""
        return self.c.public_url is not None and self.remote_ok is True

    @property
    def step(self) -> int:
        actual = current_step(self.c.has_ai(), self.connected, bool(self.devices))
        if self._editing_step is not None and self._editing_step <= actual:
            return self._editing_step
        return actual

    # --- the water bar ---------------------------------------------------------------
    @property
    def set_up(self) -> bool:
        """Setup was finished once, even if Tailscale is off right now."""
        return self.c.has_ai() and self.c.public_url is not None and bool(self.devices)

    def settle(self) -> None:
        """Show the bar once setup is finished, and the window while it is not."""
        if not self.devices_loaded:
            return
        if self.set_up and self.c.settings.island and self.island is None and self.start_island():
            self.hide()
        if self._hidden and self.island is None:
            self.show()

    def start_island(self) -> bool:
        if sys.platform != "win32":
            return False
        from jarvis_desktop.island_window import IslandWindow

        try:
            self.island = IslandWindow(
                self.root,
                lambda: None if self.server_failed() else self.c.live_status(),
                self.show,
                self.stop,
                place=self.c.settings.island_place,
                on_place=self.c.set_island_place,
                hello="JARVIS is ready · click to open",
            )
        except Exception:  # JARVIS works without it
            log.exception("the water bar could not start")
            return False
        self.c.before_pointer(self.island.let_through)
        return True

    def stop_island(self) -> None:
        if self.island is not None:
            self.c.before_pointer(None)
            self.island.close()
            self.island = None

    def toggle_island(self) -> None:
        on = not self.c.settings.island
        self.c.set_island(on)
        if on:
            self.start_island()
        else:
            self.stop_island()

    def hide(self) -> None:
        self._hidden = True
        self.root.withdraw()

    def show(self) -> None:
        self._hidden = False
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def watch_show_requests(self, asked: Callable[[], bool]) -> None:
        """Starting JARVIS a second time opens this window."""
        if asked():
            self.show()
        self.root.after(400, lambda: self.watch_show_requests(asked))

    # --- rendering -----------------------------------------------------------------
    def render(self, force: bool = False) -> None:
        self.settle()
        step = self.step
        view: tuple[Any, ...]
        if not self.devices_loaded or self.remote_ok is None:
            view = ("loading",)
        elif step < 3:
            view = ("setup", step)
        else:
            view = ("dash", tuple(d["device_id"] for d in self.devices))
        if view == self.view and not force:
            self.update_dynamic()
            return
        self.view = view
        self.qr = None
        with self.body.new_page():
            if view[0] == "loading":
                ttk.Label(self.body, text="Starting JARVIS…", style="Muted.TLabel").pack(
                    pady=px(160)
                )
            elif step < 3:
                self.render_setup(step)
            else:
                self.render_dashboard()
            self.update_dynamic()

    def render_stepper(self, step: int) -> None:
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", padx=px(24), pady=(0, px(20)))
        for i, title in enumerate(STEP_TITLES):
            if i:
                line = tk.Frame(bar, bg=BORDER_HI, height=max(1, px(1)))
                line.pack(side="left", fill="x", expand=True, padx=px(12))
            size = px(24)
            badge = tk.Canvas(bar, width=size, height=size, bg=BG, highlightthickness=0)
            fill, edge = (TEXT, None) if i == step else (None, BORDER_HI)
            badge.create_image(
                0, 0, anchor="nw", image=kit.photo(badge, kit.rounded, size, size / 2, fill, edge)
            )
            if i < step:
                tick = kit.photo(badge, kit.icon, "check", GREEN, 14)
                badge.create_image(size // 2, size // 2, image=tick)
            else:
                badge.create_text(
                    size // 2,
                    size // 2,
                    text=str(i + 1),
                    fill=BG if i == step else MUTED,
                    font=kit.font(9, True),
                )
            badge.pack(side="left")
            ttk.Label(
                bar, text=title, style="Name.TLabel", foreground=TEXT if i == step else MUTED
            ).pack(side="left", padx=(px(8), 0))

    def render_setup(self, step: int) -> None:
        if step == 0 and self._key_service == LOCAL:
            self.render_own_ai()
            return
        if step == 0 and self._key_service is not None:
            self.render_key_help(self._key_service)  # needs the whole window
            return
        self.render_stepper(step)
        (self.render_key_step, self.render_connect_step, self.render_phone_step)[step]()

    def _heading(self, title: str, text: str = "") -> None:
        """What this page is for, above its card."""
        ttk.Label(self.body, text=title, style="Head.TLabel").pack(anchor="w", padx=px(24))
        if text:
            Words(self.body, text, "Text.TLabel").pack(fill="x", padx=px(24), pady=(px(4), 0))
        ttk.Frame(self.body, height=px(16)).pack()

    def _back(self, text: str, command: Callable[[], object]) -> None:
        """The way to the page before this one, at the top left."""
        b = button(
            self.body,
            text,
            command,
            "Page",
            image=kit.photo(self.body, kit.icon, "back", MUTED, 14),
            compound="left",
        )
        b.pack(anchor="w", padx=px(16), pady=(0, px(12)))

    def go_to_step(self, step: int | None) -> None:
        self._editing_step = step
        self._key_service = None
        self.render(force=True)

    def choose_service(self, service: str | None) -> None:
        self._key_service = service
        self.render(force=True)

    def render_key_step(self) -> None:
        """Step 1a: which free AI to use. Its instructions open after the choice."""
        saved = self.c.saved_services()
        if self.c.has_ai():
            self._back("Done", lambda: self.go_to_step(None))
        self._heading(
            "Choose your free AI",
            "Pick one, and the next page shows how. With two keys, one takes over when the "
            "other is busy.",
        )
        rows = Rows(self.body)
        for service, help_ in KEY_HELP.items():
            known = service in saved
            side = rows.row(help_.title, help_.summary, "Saved" if known else "")
            if known:
                remove = partial(self.remove_key, service)
                button(side, "Remove", remove, "Ghost").pack(side="left", padx=(0, px(4)))
            button(
                side,
                "Change" if known else "Get a key",
                partial(self.choose_service, service),
                "Primary" if service == GEMINI and not known else "",
            ).pack(side="left")
        own = self.c.settings.local_ai
        side = rows.row(
            OWN_AI,
            f"{own[1]}. Nothing from your screen leaves this PC."
            if own
            else "Ollama or LM Studio. Nothing from your screen leaves this PC, but it needs a "
            "strong graphics card.",
            "In use" if own else "",
        )
        if own:
            button(side, "Remove", partial(self.use_own_ai, None), "Ghost").pack(
                side="left", padx=(0, px(4))
            )
        button(side, "Change" if own else "Set up", partial(self.choose_service, LOCAL)).pack(
            side="left"
        )
        self.key_msg = Words(self.body, style="Muted.TLabel")
        self.key_msg.pack(fill="x", padx=px(24))

    def _numbered(self, parent: tk.Misc, steps: Sequence[str]) -> None:
        table = ttk.Frame(parent, style="Card.TFrame")
        table.pack(fill="x")
        table.columnconfigure(1, weight=1)
        for n, text in enumerate(steps, 1):
            ttk.Label(table, text=str(n), style="Card.Muted.TLabel").grid(
                row=n, column=0, sticky="nw", padx=(0, px(12)), pady=(px(4), 0)
            )
            Words(table, text).grid(row=n, column=1, sticky="ew", pady=px(3))

    def render_own_ai(self) -> None:
        """Step 1c: pick a model of an AI program that runs on this PC."""
        self._back("Choose another AI", lambda: self.choose_service(None))
        self._heading(OWN_AI, "Nothing from your screen leaves this PC.")
        card = Panel(self.body, gap=16)
        self._numbered(
            card,
            (
                "Install Ollama or LM Studio and download a model that sees pictures, "
                "for example gemma3:12b or qwen2.5vl:7b.",
                "Set its context length to 16384 or more. With less it forgets half the question.",
                "Start it, then press Search.",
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
            "Use this model",
            lambda: self.use_own_ai(self.own_models.get(self.own_choice.get())),
            "Primary",
        )
        self.key_btn.state(["disabled"])
        self.key_btn.pack(side="right")
        button(row, "Search", self.search_own_ai).pack(side="right", padx=(0, px(8)))
        Words(
            self.body,
            "Your own AI cannot listen. To talk to JARVIS, add a Gemini key as well: it then "
            "hears your voice and gets nothing else.",
            "Muted.TLabel",
        ).pack(fill="x", padx=px(24), pady=(0, px(24)))
        self.search_own_ai()

    def search_own_ai(self) -> None:
        self.key_msg.config(text="Looking for an AI program on this PC…", foreground=MUTED)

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
                self.key_msg.config(text=f"{len(names)} found.", foreground=MUTED)
            else:
                self.key_msg.config(
                    text="Nothing found. Is the program running, with a model downloaded? "
                    "In LM Studio, also start its server.",
                    foreground=RED_TEXT,
                )

        self.in_background(self.c.find_local_ai, done)

    def use_own_ai(self, choice: tuple[str, str] | None) -> None:
        problem = self.c.set_local_ai(choice)
        if problem:
            self.key_msg.config(text=problem, foreground=RED_TEXT)
        elif choice:
            self.go_to_step(None)
        else:
            self.render(force=True)

    def render_key_help(self, service: str) -> None:
        """Step 1b: how to get this key, and where to paste it."""
        help_ = KEY_HELP[service]
        self._back("Choose another AI", lambda: self.choose_service(None))
        self._heading(f"Get a free {help_.title} key")
        card = Panel(self.body, gap=16)
        self._numbered(card, help_.steps)
        links = ttk.Frame(card, style="Card.TFrame")
        links.pack(fill="x", pady=(px(16), px(20)))
        for name, url in help_.links:
            button(links, name, _open(url)).pack(side="left", padx=(0, px(8)))
        ttk.Label(card, text="Your key", style="Card.Name.TLabel").pack(anchor="w")
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x", pady=(px(6), 0))
        self.key_btn = button(row, "Save key", self.save_key, "Primary")
        self.key_btn.pack(side="right", padx=(px(8), 0), fill="y")
        self.key_entry = ttk.Entry(row, show="•", font=kit.font())
        self.key_entry.pack(side="left", fill="x", expand=True)
        self.key_entry.bind("<Return>", lambda _e: self.save_key())
        self.key_entry.focus_set()
        self.key_msg = Words(card, style="Card.Muted.TLabel")
        self.key_msg.pack(fill="x", pady=(px(8), 0))
        Words(
            self.body,
            f"{help_.note} The key itself stays in Windows Credential Manager on this PC.",
            "Muted.TLabel",
        ).pack(fill="x", padx=px(24), pady=(0, px(24)))

    def render_connect_step(self) -> None:
        if self.connected:
            self._back("Keep the current connection", lambda: self.go_to_step(None))
        else:
            self._back("AI key", lambda: self.go_to_step(0))
        self._heading(
            "Connect your PC",
            "Your phone reaches this PC through Tailscale: a free, private connection that "
            "works from anywhere. Nothing is opened to the internet.",
        )
        card = Panel(self.body)
        self._numbered(
            card,
            (
                "Press Connect. JARVIS installs Tailscale if it is missing; click Yes when "
                "Windows asks.",
                "A sign-in page opens. Sign in with Google.",
            ),
        )
        self.conn_btn = button(card, "Connect", self.connect, "Primary")
        self.conn_btn.pack(fill="x", pady=(px(20), px(12)))
        self.conn_status = Words(card, style="Card.Muted.TLabel")
        self.conn_status.pack(fill="x")
        if not self.connect_busy and not self.connect_msg:
            self.detect_tailscale()

    def render_phone_step(self) -> None:
        self._back("Connection", lambda: self.go_to_step(1))
        self._heading("Pair your phone or another device")
        card = Panel(self.body)
        self.qr = QrPanel(card)
        self.qr.frame.pack(fill="x")
        button(card, "New code", self.pair).pack(pady=(px(12), 0))
        self.pair()

    def _section(self, title: str) -> ttk.Frame:
        head = ttk.Frame(self.body)
        head.pack(fill="x", padx=px(24), pady=(0, px(8)))
        ttk.Label(head, text=title, style="Name.TLabel").pack(side="left")
        return head

    def render_dashboard(self) -> None:
        status = Panel(self.body)
        self.dash_title = ttk.Label(status, text="", style="Card.Head.TLabel")
        self.dash_title.pack(anchor="w")
        self.dash_text = Words(status)
        self.dash_text.pack(fill="x", pady=(px(2), px(16)))
        self.dash_actions = ttk.Frame(status, style="Card.TFrame")
        self.dash_actions.pack(fill="x")
        self.stop_btn = WaterButton(self.dash_actions, "STOP", self.stop)
        self.stop_btn.pack(side="left", fill="x", expand=True)
        self.resume_btn = button(self.dash_actions, "Resume", self.resume, "Primary")

        head = self._section("Devices that can control this PC")
        button(head, "Add another device", self.open_pair_window, "Page").pack(side="right")
        phones = Rows(self.body)
        for d in self.devices:
            device_id, name = str(d["device_id"]), str(d.get("name") or "Phone")
            side = phones.row(name)
            button(side, "Remove", partial(self.revoke, device_id, name)).pack()

        self._section("Settings")
        settings = Rows(self.body)
        side = settings.row("AI", self._ai_names())
        button(side, "AI keys", lambda: self.go_to_step(0)).pack()
        side = settings.row("Connection", self.c.public_url or "Not connected")
        button(side, "Reconnect", lambda: self.go_to_step(1)).pack()
        if sys.platform == "win32":
            self.island_on = tk.BooleanVar(value=self.c.settings.island)
            side = settings.row("Water bar", "Shows what JARVIS does at the top of the screen")
            ttk.Checkbutton(
                side,
                text="Water bar",
                style="Switch.TCheckbutton",
                variable=self.island_on,
                command=self.toggle_island,
                cursor="hand2",
            ).pack()
        side = settings.row("Quit JARVIS", "Your phone cannot use this PC until you start it again")
        button(side, "Quit", self.quit, "Danger").pack()

    def _ai_names(self) -> str:
        names = [KEY_HELP[s].title for s in self.c.saved_services() if s in KEY_HELP]
        if self.c.settings.local_ai:
            names.insert(0, self.c.settings.local_ai[1])
        return ", ".join(names) or "No key yet"

    def update_dynamic(self) -> None:
        label, colour, sentence = status_view(self.status)
        if not self.status_loaded:
            label, colour = "Starting", MUTED
        self.state_lbl.config(text=label)
        self.state_dot.config(image=kit.photo(self.root, kit.dot, colour))
        if self.view and self.view[0] == "dash":
            self.dash_title.config(text={"Ready": "Ready", "Working": "Working…"}.get(label, label))
            self.dash_text.config(text=sentence)
            stopped = self.status is not None and self.status.get("state") == "stopped"
            if stopped and not self.resume_btn.winfo_manager():
                self.resume_btn.pack(
                    side="left",
                    fill="both",
                    expand=True,
                    padx=(px(8), 0),
                    pady=px(9),
                    after=self.stop_btn,
                )
            elif not stopped and self.resume_btn.winfo_manager():
                self.resume_btn.pack_forget()
        if self.qr is not None:
            self.qr.tick()
        if self.pair_window is not None and self.pair_qr is not None:
            self.pair_qr.tick()
        if self.view == ("setup", 1):
            self.conn_btn.state(["disabled"] if self.connect_busy else ["!disabled"])
            self.conn_status.config(text=self.connect_msg)

    # --- actions -----------------------------------------------------------------
    def save_key(self) -> None:
        if self._key_busy:
            return
        key = self.key_entry.get()
        self._key_busy = True
        self.key_btn.state(["disabled"])
        self.key_msg.config(text="Checking the key…", foreground=MUTED)
        page = self._key_service

        def done(r: Any) -> None:
            self._key_busy = False
            problem = "Something went wrong. Try again." if isinstance(r, Exception) else r
            if page is None or self._key_service != page:  # the user went elsewhere
                self.render(force=True)
                return
            if problem:
                self.key_btn.state(["!disabled"])
                self.key_msg.config(text=problem, foreground=RED_TEXT)
                return
            self.go_to_step(None)

        self.in_background(lambda: self.c.save_api_key(key), done)

    def remove_key(self, service: str) -> None:
        name = KEY_HELP[service].title
        if not self.sure(f"Remove the {name} key?", "It is deleted from this PC.", "Remove"):
            return
        problem = self.c.remove_api_key(service)
        self.render(force=True)
        if problem:
            self.key_msg.config(text=problem, foreground=RED_TEXT)

    def check_remote(self, force: bool = False) -> None:
        """Re-check Tailscale Serve (read-only) at start and every 30 s."""
        now = time.monotonic()
        if not force and now - self._remote_checked_at < 30:
            return
        self._remote_checked_at = now

        def work() -> Any:
            from jarvis_desktop.connect import remote_status

            return remote_status(self.c.settings.port)

        def done(r: Any) -> None:
            if isinstance(r, Exception):
                self.remote_ok = bool(self.remote_ok)
            else:
                if r.serving and r.hostname and f"https://{r.hostname}" != self.c.public_url:
                    self.c.set_public_hostname(r.hostname)
                was = self.remote_ok
                self.remote_ok = bool(r.serving)
                if was and not self.remote_ok:
                    self.connect_msg = "Phone access turned off. Press Connect to turn it on."
            self.render()

        self.in_background(work, done)

    def detect_tailscale(self) -> None:
        def work() -> str | None:
            from jarvis_desktop.setup_wizard import detect_tailscale_name, find_tailscale

            exe = find_tailscale()
            if exe is None:
                return "Tailscale is not installed yet. Connect will install it."
            name = detect_tailscale_name(exe)
            if name:
                return (
                    f"Tailscale is on ({name}), but phone access is off. "
                    "Press Connect to turn it on."
                )
            return "Tailscale is installed. Press Connect to sign in."

        def done(msg: Any) -> None:
            if isinstance(msg, str) and not self.connect_busy and not self.connect_msg:
                self.connect_msg = msg
                self.update_dynamic()

        self.in_background(work, done)

    def connect(self) -> None:
        from jarvis_desktop.connect import connect

        self.connect_busy = True
        self.connect_msg = "Working…"
        self.update_dynamic()

        def report(text: str) -> None:
            def apply() -> None:
                self.connect_msg = text
                self.update_dynamic()

            self.root.after(0, apply)

        def done(result: Any) -> None:
            self.connect_busy = False
            if isinstance(result, Exception):
                self.connect_msg = "Something went wrong. Press Connect to try again."
            else:
                # Save the address only once Serve works: before that the phone
                # could not reach the PC, so pairing must not be offered yet.
                if result.ok and result.hostname:
                    self.c.set_public_hostname(result.hostname)
                if result.ok:
                    self.remote_ok = True
                    self.connect_msg = ""
                    self._editing_step = None
                    self.render(force=True)
                    return
                self.connect_msg = result.message
            self.update_dynamic()

        self.in_background(lambda: connect(self.c.settings.port, report), done)

    def pair(self, panel: QrPanel | None = None) -> None:
        target = panel or self.qr
        if target is None:
            return
        if not self.connected:
            target.clear("Connect first, then pair the phone.")
            return

        def done(result: Any) -> None:
            with contextlib.suppress(tk.TclError):  # panel closed meanwhile
                if isinstance(result, Exception):
                    target.clear("Could not create a code. Try again.")
                    return
                self._known_devices = {str(d["device_id"]) for d in self.devices}
                target.show(result)

        self.in_background(self.c.start_pairing, done)

    def open_pair_window(self) -> None:
        if self.pair_window is not None:
            self.pair_window.lift()
            return
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.title("Add a device")
        win.configure(bg=CARD)
        win.resizable(False, False)
        frame = ttk.Frame(win, style="Card.TFrame", padding=px(24))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Add a device", style="Card.Head.TLabel").pack(
            anchor="w", pady=(0, px(16))
        )
        self.pair_qr = QrPanel(frame)
        self.pair_qr.frame.pack(fill="x")

        def close() -> None:
            self.pair_window = None
            self.pair_qr = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", lambda _e: close())
        row = ttk.Frame(frame, style="Card.TFrame")
        row.pack(fill="x", pady=(px(20), 0))
        button(row, "Close", close).pack(side="right")
        button(row, "New code", lambda: self.pair(self.pair_qr), "Ghost").pack(side="left")
        self.pair_window = win
        kit.place_over(win, self.root)
        kit.dark_frame(win)
        win.deiconify()
        self.pair(self.pair_qr)

    def sure(self, title: str, text: str, action: str) -> bool:
        """Asks before something is removed or ended."""
        return kit.ask(self.root, title, text, (("Cancel", ""), (action, "Danger"))) == 1

    def stop(self) -> None:
        self.in_background(self.c.stop, lambda _r: None)

    def resume(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                kit.ask(self.root, "Could not resume yet", "Try again in a moment.")

        self.in_background(self.c.resume, done)

    def revoke(self, device_id: str, name: str) -> None:
        if self.sure(f"Remove {name}?", "It can no longer control this PC.", "Remove"):
            self.in_background(lambda: self.c.revoke(device_id), lambda _r: self.poll_once())

    # --- periodic refresh ------------------------------------------------------------
    def poll_once(self, then: Callable[[], object] | None = None) -> None:
        def work() -> tuple[Any, Any]:
            return self.c.status(), self.c.devices()

        def done(result: Any) -> None:
            if self.server_failed() and not self._failure_shown:
                self._failure_shown = True
                kit.ask(
                    self.root,
                    "JARVIS's background service stopped",
                    "Another copy may be running, "
                    f"or port {self.c.settings.port} is used by another program.\n\n"
                    "Restart the PC, then open JARVIS again.",
                )
            if isinstance(result, Exception):
                self.status, self.status_loaded = None, True
                self.devices_loaded = True  # show setup/offline rather than "Starting" forever
            else:
                self.status, devices = result
                self.status_loaded = True
                self.on_devices(devices)
            self.render()
            if then is not None:
                then()

        self.in_background(work, done)

    def poll(self) -> None:
        self.check_remote()
        self.poll_once(lambda: self.root.after(2000, self.poll))

    def on_devices(self, devices: list[dict[str, Any]]) -> None:
        ids = {str(d["device_id"]) for d in devices}
        if self._known_devices is not None and ids - self._known_devices:
            # A phone paired while a QR code was showing.
            self._known_devices = None
            if self.pair_window is not None:
                self.pair_window.destroy()
                self.pair_window = None
                self.pair_qr = None
            if self._editing_step is None:
                kit.ask(self.root, "Device paired", "You can now use JARVIS from it.")
        self.devices = devices
        self.devices_loaded = True

    def quit(self) -> None:
        text = "Your phone cannot use this PC until you start JARVIS again."
        if self.sure("Quit JARVIS?", text, "Quit"):
            self.shut_down()

    def shut_down(self) -> None:
        self.stop_island()
        self.runtime.request_exit()
        self.root.after(300, self.root.destroy)

    def on_close(self) -> None:
        if self.island is not None:
            self.hide()  # the bar stays, and opens this window again
            return
        answer = kit.ask(
            self.root,
            "Keep JARVIS running?",
            "In the background your phone can still use this PC.",
            (("Quit JARVIS", "Danger"), ("Keep running", "Primary")),
        )
        if answer is None:
            return
        if answer == 1:
            self.root.iconify()
            return
        self.shut_down()


def _already_running(settings: Settings) -> bool:
    import urllib.request

    try:
        url = f"http://127.0.0.1:{settings.port}/v1/healthz"
        with urllib.request.urlopen(url, timeout=2) as resp:
            return bool(resp.status == 200)
    except OSError:
        return False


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
        self._k.SetEvent.argtypes = (wintypes.HANDLE,)
        self._k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        # Opens the same event if it exists. "Local": this Windows session only.
        self._event = self._k.CreateEventW(None, False, False, f"Local\\JARVIS-show-{port}")

    def send(self) -> None:
        import ctypes

        if sys.platform != "win32":
            raise OSError("Windows only")
        ctypes.WinDLL("user32").AllowSetForegroundWindow(-1)  # any process may come forward
        self._k.SetEvent(self._event)

    def asked(self) -> bool:
        return bool(self._k.WaitForSingleObject(self._event, 0) == 0)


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
    if _already_running(settings):
        if sys.platform == "win32":
            ShowRequest(settings.port).send()
        else:
            tk.Tk().withdraw()
            messagebox.showinfo("JARVIS", "JARVIS is already running (check the taskbar).")
        return 0

    from jarvis_desktop.runtime import AdminRefusedError, Runtime

    try:
        runtime = Runtime(settings)
    except AdminRefusedError:
        tk.Tk().withdraw()
        messagebox.showerror("JARVIS", "Please start JARVIS normally, not 'as administrator'.")
        return 2
    except Exception as e:  # bad apps.toml, database problem, ...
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

    root = tk.Tk()
    controller = Controller(settings, runtime)
    window = JarvisWindow(root, controller, runtime)
    window.server_failed = lambda: bool(failures) or not server.is_alive()
    if sys.platform == "win32":
        window.watch_show_requests(ShowRequest(settings.port).asked)
        if settings.island and controller.has_ai() and controller.public_url:
            window.hide()  # probably set up: settle() shows the window if it is not
    if ns.minimized and not window._hidden:
        root.iconify()
    root.mainloop()
    runtime.request_exit()
    server.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
