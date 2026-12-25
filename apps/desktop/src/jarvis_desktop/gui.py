"""The JARVIS window (JARVIS.exe): everything a non-technical user needs.

First run is a two-step setup:

1. Choose a free AI and add its key.
2. Scan the QR code with a phone.

After that only the water ball stays on the screen (island.py). Clicking it, or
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
from typing import Any, Literal

from jarvis_desktop import __version__
from jarvis_desktop import window_kit as kit
from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.controller import Controller, Pairing, qr_matrix
from jarvis_desktop.key_help import KEY_HELP
from jarvis_desktop.logging_setup import configure_logging
from jarvis_desktop.security.secrets import GEMINI
from jarvis_desktop.window_kit import (
    ACCENT,
    BG,
    CARD,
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

LOCAL = "local"  # the page for the user's own AI, next to the key services
OWN_AI = "An AI on this PC"
RELEASES_URL = "https://github.com/ampfibi1/Jarvis/releases/latest"

Page = Literal["pair", "ai", "dash"]


def _redirect_stdio(data_dir: Path) -> None:
    """Windowed builds have no console: send output to a log file instead."""
    if sys.stderr is None or sys.stdout is None:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stream = open(logs / "jarvis-window.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def page(has_phone: bool, ai_open: bool) -> Page:
    """What the window shows. Seeing and controlling the PC needs no AI, so a missing
    key never stands between the installation and the QR code."""
    if ai_open:
        return "ai"
    return "dash" if has_phone else "pair"


def connection_text(relay: bool, relay_online: bool, direct_online: bool) -> str:
    """How phones reach this PC right now."""
    if relay_online:
        return "From anywhere, end-to-end encrypted"
    if direct_online:
        rest = ". Reconnecting for other networks…" if relay else ""
        return f"On the same Wi-Fi, end-to-end encrypted{rest}"
    return "Waiting for the internet connection…" if relay else "Not connected"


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
    if status.get("planner") == "not_configured":
        return "Ready", GREEN, "Your phone can see and control this PC."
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

    Used by the setup and by 'Add another device'.
    """

    SIZE = 232

    def __init__(self, parent: tk.Misc, explain: bool = True) -> None:
        self.pairing: Pairing | None = None
        self.explain = explain
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.steps = ttk.Frame(self.frame, style="Card.TFrame")
        self.steps.pack(fill="x")
        self.size = px(self.SIZE)
        tile = ttk.Frame(self.frame, style="Tile.TFrame", padding=px(12))
        tile.pack(pady=(px(16), px(12)))
        self.canvas = tk.Canvas(
            tile, width=self.size, height=self.size, bg="white", highlightthickness=0
        )
        self.canvas.pack()
        self.info_lbl = ttk.Label(self.frame, text="", style="Card.Muted.TLabel")
        self.info_lbl.pack(pady=(px(2), 0))
        self.refresh()

    def step_lines(self) -> tuple[tuple[str, str | None, str | None], ...]:
        """(text, link text, link) for each step."""
        if not self.explain:
            return ()
        if self.pairing is not None and self.pairing.browser:
            return (
                ("Scan this with your phone's camera. JARVIS opens.", None, None),
                ("Have the Android app? Scan it there instead", "Get the app", RELEASES_URL),
            )
        return (
            ("Install the JARVIS app on your phone", "Download APK", RELEASES_URL),
            ("Open it on the same Wi-Fi and tap Scan QR code", None, None),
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

    def waiting(self) -> bool:
        """Still on the screen, without a code."""
        return self.pairing is None and bool(self.frame.winfo_exists())

    def tick(self) -> None:
        p = self.pairing
        if p is None:
            return
        left = p.expires_at - time.monotonic()
        if left <= 0:
            self.clear("This code expired. Press New code for another.")
        else:
            self.info_lbl.config(text=f"Works once, for {countdown_text(left)}")

    def clear(self, message: str = "") -> None:
        self.pairing = None
        self.canvas.delete("all")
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
        self._ai_open = False  # the AI page is in front of the others
        self.server_failed: Callable[[], bool] = lambda: False
        self._failure_shown = False
        self.ai_wanted = threading.Event()  # a phone asked for the AI page
        self._key_service: str | None = None  # whose instructions are open
        self._key_busy = False

        self.island: Any = None
        self._hidden = False  # only the water ball is on the screen

        root.title("JARVIS")
        root.configure(bg=BG)
        kit.setup(root)
        # In the middle of the display, clear of the water ball above and the taskbar below.
        wide, high = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = px(560), min(px(820), high - 2 * px(72))
        x, y = (wide - width) // 2 - px(7), (high - height) // 2 - px(16)  # less the window's frame
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.minsize(px(500), min(px(560), height))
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
    def page(self) -> Page:
        return page(bool(self.devices), self._ai_open)

    # --- the water ball --------------------------------------------------------------
    @property
    def set_up(self) -> bool:
        return self.page == "dash"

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
            )
        except Exception:  # JARVIS works without it
            log.exception("the water ball could not start")
            return False
        self.c.before_pointer(self.island.let_through)
        return True

    def stop_island(self) -> None:
        if self.island is not None:
            self.c.before_pointer(None)
            self.island.close()
            self.island = None

    def toggle_ask_each(self) -> None:
        self.c.set_ask_every_click(self.ask_each.get())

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

    def watch_ai_requests(self) -> None:
        self._answer_ai_request()
        self.root.after(400, self.watch_ai_requests)

    def _answer_ai_request(self) -> None:
        if not self.ai_wanted.is_set():
            return
        self.ai_wanted.clear()
        if not self._ai_open:
            self.open_ai()
        self.show()

    # --- rendering -----------------------------------------------------------------
    def render(self, force: bool = False) -> None:
        self.settle()
        view: tuple[Any, ...]
        if not self.devices_loaded:
            view = ("loading",)
        elif self.page == "dash":
            view = ("dash", tuple(d["device_id"] for d in self.devices))
        else:
            view = (self.page,)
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
            elif view[0] == "ai":
                self.render_ai()
            elif view[0] == "pair":
                self.render_pairing()
            else:
                self.render_dashboard()
            self.update_dynamic()

    def render_ai(self) -> None:
        if self._key_service == LOCAL:
            self.render_own_ai()
        elif self._key_service is not None:
            self.render_key_help(self._key_service)
        else:
            self.render_services()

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

    def open_ai(self, service: str | None = None) -> None:
        """Turn on talking and AI, or change it."""
        self._ai_open, self._key_service = True, service
        self.render(force=True)

    def close_ai(self) -> None:
        self._ai_open, self._key_service = False, None
        self.render(force=True)

    def choose_service(self, service: str | None) -> None:
        self._key_service = service
        self.render(force=True)

    def render_services(self) -> None:
        """Which free AI to use. Its instructions open after the choice."""
        saved = self.c.saved_services()
        self._back("Done" if self.c.has_ai() else "Back", self.close_ai)
        self._heading(
            "Turn on talking and AI",
            "Pick a free AI, and the next page shows how. It takes about 2 minutes. With two "
            "keys, one takes over when the other is busy.",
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
            self.close_ai()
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

    def render_pairing(self) -> None:
        """All there is after the installation: scan, and the phone shows the PC."""
        camera = bool(self.c.settings.relay)  # a web address, so no app is needed
        self._heading(
            "Scan this with your phone's camera" if camera else "Connect your phone",
            "Then you see and control this PC from your phone. Only a phone that scanned the "
            "code can do that, and nobody in between can read what they say.",
        )
        card = Panel(self.body)
        self.qr = QrPanel(card, explain=not camera)
        self.qr.frame.pack(fill="x")
        button(card, "New code", self.pair).pack(pady=(px(12), 0))
        if camera:
            row = ttk.Frame(self.body)
            row.pack(padx=px(24), pady=(0, px(24)))
            ttk.Label(row, text="The Android app can scan it too", style="Muted.TLabel").pack(
                side="left"
            )
            button(row, "Get the app", _open(RELEASES_URL), "Page").pack(side="left")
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
        self.stop_btn = button(self.dash_actions, "STOP", self.stop, "Stop")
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
        on = self.c.has_ai()
        side = settings.row("Talking and AI", self._ai_names())
        button(side, "Change" if on else "Turn on", self.open_ai, "" if on else "Primary").pack()
        self.ask_each = tk.BooleanVar(value=self.c.settings.ai_click_approval == "always")
        side = settings.row(
            "Ask before every click", "Off: asks once per app in a task, and before risky steps"
        )
        ttk.Checkbutton(
            side,
            text="Ask before every click",
            style="Switch.TCheckbutton",
            variable=self.ask_each,
            command=self.toggle_ask_each,
            cursor="hand2",
        ).pack()
        settings.row("Connection", self.connection())
        self.connection_lbl = settings.text
        if self.c.settings.relay:
            self.direct_on = tk.BooleanVar(value=self.c.settings.direct)
            side = settings.row(
                "Direct on the same Wi-Fi", "Works without internet. Windows asks once to allow it"
            )
            ttk.Checkbutton(
                side,
                text="Direct on the same Wi-Fi",
                style="Switch.TCheckbutton",
                variable=self.direct_on,
                command=self.toggle_direct,
                cursor="hand2",
            ).pack()
        if sys.platform == "win32":
            self.island_on = tk.BooleanVar(value=self.c.settings.island)
            side = settings.row(
                "Water ball", "Shows at the top of the screen when JARVIS listens or works"
            )
            ttk.Checkbutton(
                side,
                text="Water ball",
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
        return ", ".join(names) or "Off"

    def update_dynamic(self) -> None:
        label, colour, sentence = status_view(self.status)
        if not self.status_loaded:
            label, colour = "Starting", MUTED
        self.state_lbl.config(text=label)
        self.state_dot.config(image=kit.photo(self.root, kit.dot, colour))
        if self.view and self.view[0] == "dash":
            self.dash_title.config(text={"Ready": "Ready", "Working": "Working…"}.get(label, label))
            self.dash_text.config(text=sentence)
            if self.connection_lbl is not None:
                self.connection_lbl.config(text=self.connection())
            stopped = self.status is not None and self.status.get("state") == "stopped"
            if stopped and not self.resume_btn.winfo_manager():
                self.resume_btn.pack(
                    side="left",
                    fill="both",
                    expand=True,
                    padx=(px(8), 0),
                    after=self.stop_btn,
                )
            elif not stopped and self.resume_btn.winfo_manager():
                self.resume_btn.pack_forget()
        if self.qr is not None:
            self.qr.tick()
        if self.pair_window is not None and self.pair_qr is not None:
            self.pair_qr.tick()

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
            self.close_ai()

        self.in_background(lambda: self.c.save_api_key(key), done)

    def remove_key(self, service: str) -> None:
        name = KEY_HELP[service].title
        if not self.sure(f"Remove the {name} key?", "It is deleted from this PC.", "Remove"):
            return
        problem = self.c.remove_api_key(service)
        self.render(force=True)
        if problem:
            self.key_msg.config(text=problem, foreground=RED_TEXT)

    def connection(self) -> str:
        link = self.c.link
        if link is None:
            return "Not connected"
        return connection_text(bool(link.relay), link.relay_online, link.direct_online)

    def toggle_direct(self) -> None:
        on = not self.c.settings.direct
        self.in_background(lambda: self.c.set_direct(on), lambda _r: self.update_dynamic())

    def pair(self, panel: QrPanel | None = None) -> None:
        target = panel or self.qr
        if target is None:
            return
        if self.c.link is not None and not self.c.link.online:
            target.clear("Connecting…")
            self.root.after(1000, lambda: self.pair(target) if target.waiting() else None)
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
        self.poll_once(lambda: self.root.after(2000, self.poll))

    def on_devices(self, devices: list[dict[str, Any]]) -> None:
        ids = {str(d["device_id"]) for d in devices}
        if self._known_devices is not None and ids - self._known_devices:
            # A phone paired while a QR code was showing. The first one shows the PC now,
            # which says more than a message here.
            another = bool(self._known_devices)
            self._known_devices = None
            if self.pair_window is not None:
                self.pair_window.destroy()
                self.pair_window = None
                self.pair_qr = None
            if another:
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
    runtime.state.open_ai_setup = window.ai_wanted.set
    window.watch_ai_requests()
    if sys.platform == "win32":
        window.watch_show_requests(ShowRequest(settings.port).asked)
        if settings.island and runtime.has_phones():
            window.hide()  # set up: only the water ball shows
    if ns.minimized and not window._hidden:
        root.iconify()
    root.mainloop()
    runtime.request_exit()
    server.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
