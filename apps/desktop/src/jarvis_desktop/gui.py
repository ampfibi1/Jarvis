"""The JARVIS window (JARVIS.exe): everything a non-technical user needs.

First run is a three-step setup:

1. Choose a free AI and add its key.
2. Connect (sets up Tailscale so the phone can reach this PC from anywhere).
3. Pair a phone by scanning a QR code.

After that the window is a small dashboard: status, STOP / Resume, paired
phones (add or remove) and settings.

The agent runs in a background thread of this process; the window talks to it
through the loopback API (see controller.py). The GUI-free logic lives in
controller.py and in the small pure functions below, which are unit tested.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import logging
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from jarvis_desktop import __version__
from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.controller import Controller, Pairing, qr_matrix
from jarvis_desktop.key_help import KEY_HELP
from jarvis_desktop.logging_setup import configure_logging

log = logging.getLogger("jarvis_desktop")

RELEASES_URL = "https://github.com/ampfibi1/Jarvis/releases/latest"
TAILSCALE_PLAY_URL = "https://play.google.com/store/apps/details?id=com.tailscale.ipn"

# Palette (Tailwind-like neutrals with one blue accent).
BG = "#f1f5f9"
CARD = "#ffffff"
BORDER = "#e2e8f0"
TEXT = "#0f172a"
MUTED = "#64748b"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
HEADER = "#0f172a"
GREEN = "#16a34a"
AMBER = "#d97706"
RED = "#dc2626"
RED_DARK = "#b91c1c"
FONT = "Segoe UI"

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
        return "Offline", RED, "JARVIS is not running. Close and reopen this window."
    if status.get("state") == "stopped":
        return "Stopped", RED, "Nothing will run until you press Resume."
    # The agent keeps reporting the last task after it ends.
    task = status.get("active_task")
    if task and task.get("state") not in ("completed", "failed", "cancelled"):
        return "Working", AMBER, "Doing a task from your phone. Press STOP to cancel it."
    return "Ready", GREEN, "Your phone can give instructions."


def countdown_text(seconds_left: float) -> str:
    left = max(0, int(seconds_left))
    return f"{left // 60}:{left % 60:02d}"


def _open(url: str) -> Callable[..., None]:
    def handler(*_args: Any) -> None:
        webbrowser.open(url)

    return handler


def _setup_style(root: tk.Tk) -> ttk.Style:
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, font=(FONT, 10))
    style.configure("Card.TFrame", background=CARD)
    style.configure("Header.TFrame", background=HEADER)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Card.TLabel", background=CARD, foreground=TEXT)
    style.configure("Muted.TLabel", background=CARD, foreground=MUTED)
    style.configure("Title.TLabel", background=CARD, foreground=TEXT, font=(FONT, 14, "bold"))
    style.configure("Small.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
    style.configure("Link.TLabel", background=CARD, foreground=ACCENT, font=(FONT, 10, "underline"))
    style.configure("Code.TLabel", background=CARD, foreground=TEXT, font=("Consolas", 16, "bold"))
    style.configure(
        "TEntry", fieldbackground="#f8fafc", bordercolor=BORDER, lightcolor=BORDER, padding=6
    )
    for name, bg, active in (
        ("Primary", ACCENT, ACCENT_DARK),
        ("Danger", RED, RED_DARK),
    ):
        style.configure(
            f"{name}.TButton",
            background=bg,
            foreground="white",
            bordercolor=bg,
            lightcolor=bg,
            darkcolor=bg,
            focuscolor=bg,
            font=(FONT, 10, "bold"),
            padding=(16, 8),
        )
        style.map(
            f"{name}.TButton",
            background=[("disabled", "#94a3b8"), ("active", active)],
            bordercolor=[("active", active)],
            lightcolor=[("active", active)],
            darkcolor=[("active", active)],
        )
    style.configure("Big.Danger.TButton", font=(FONT, 16, "bold"), padding=(16, 14))
    style.configure(
        "TButton",
        background="#f8fafc",
        bordercolor=BORDER,
        lightcolor="#f8fafc",
        darkcolor=BORDER,
        focuscolor=BORDER,
        padding=(12, 6),
    )
    style.map("TButton", background=[("active", "#e2e8f0")])
    return style


class Card(ttk.Frame):
    """A white panel with a thin border."""

    def __init__(self, parent: tk.Misc, **pack: Any) -> None:
        outer = tk.Frame(parent, bg=BORDER)
        outer.pack(fill="x", padx=16, pady=(0, 12), **pack)
        super().__init__(outer, style="Card.TFrame", padding=16)
        self.pack(fill="both", expand=True, padx=1, pady=1)


class QrPanel:
    """QR code + one-time code + countdown, used by step 3 and 'Add a phone'."""

    SIZE = 240

    def __init__(self, parent: tk.Misc) -> None:
        self.frame = ttk.Frame(parent, style="Card.TFrame")
        self.canvas = tk.Canvas(
            self.frame, width=self.SIZE, height=self.SIZE, bg="white", highlightthickness=0
        )
        self.canvas.pack(pady=(4, 6))
        self.code_lbl = ttk.Label(self.frame, text="", style="Code.TLabel")
        self.code_lbl.pack()
        self.info_lbl = ttk.Label(self.frame, text="", style="Muted.TLabel")
        self.info_lbl.pack()
        self.pairing: Pairing | None = None

    def show(self, pairing: Pairing) -> None:
        self.pairing = pairing
        self.draw(pairing.link or "")
        self.tick()

    def draw(self, text: str) -> None:
        self.canvas.delete("all")
        if not text:
            return
        m = qr_matrix(text)
        cell = max(1, self.SIZE // len(m))
        off = (self.SIZE - cell * len(m)) // 2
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
            self.clear("Code expired. Press the button to get a new one.")
        else:
            self.code_lbl.config(text=p.code)
            self.info_lbl.config(text=f"Code works for {countdown_text(left)}")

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

        root.title("JARVIS")
        root.configure(bg=BG)
        root.geometry("520x720")
        root.minsize(480, 640)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        _setup_style(root)
        self._set_icon()

        header = tk.Frame(root, bg=HEADER)
        header.pack(fill="x")
        inner = tk.Frame(header, bg=HEADER)
        inner.pack(fill="x", padx=16, pady=12)
        tk.Label(inner, text="JARVIS", bg=HEADER, fg="white", font=(FONT, 18, "bold")).pack(
            side="left"
        )
        tk.Label(
            inner,
            text=f"  PC assistant  v{__version__}",
            bg=HEADER,
            fg="#94a3b8",
            font=(FONT, 10),
        ).pack(side="left", pady=(6, 0))
        self.pill = tk.Label(
            inner,
            text="Starting",
            bg="#334155",
            fg="white",
            font=(FONT, 9, "bold"),
            padx=10,
            pady=3,
        )
        self.pill.pack(side="right")

        self.body = ttk.Frame(root)
        self.body.pack(fill="both", expand=True, pady=(12, 0))
        footer = ttk.Label(
            root,
            text="Emergency stop from the keyboard: Ctrl+Alt+Shift+S",
            style="Small.TLabel",
        )
        footer.pack(side="bottom", pady=(0, 8))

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

    def clear_body(self) -> None:
        for w in self.body.winfo_children():
            w.destroy()
        self.qr = None

    @property
    def connected(self) -> bool:
        """The phone can reach this PC: address known and Serve forwarding to JARVIS."""
        return self.c.public_url is not None and self.remote_ok is True

    @property
    def step(self) -> int:
        actual = current_step(self.c.has_api_key(), self.connected, bool(self.devices))
        if self._editing_step is not None and self._editing_step <= actual:
            return self._editing_step
        return actual

    # --- rendering -----------------------------------------------------------------
    def render(self, force: bool = False) -> None:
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
        self.clear_body()
        if view[0] == "loading":
            ttk.Label(self.body, text="Starting JARVIS…", font=(FONT, 12)).pack(pady=40)
        elif step < 3:
            self.render_setup(step)
        else:
            self.render_dashboard()
        self.update_dynamic()

    def render_stepper(self, step: int) -> None:
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", padx=16, pady=(0, 12))
        for i, title in enumerate(STEP_TITLES):
            done = i < step
            colour = GREEN if done else (ACCENT if i == step else "#cbd5e1")
            cell = ttk.Frame(bar)
            cell.pack(side="left", expand=True, fill="x")
            dot = tk.Label(
                cell,
                text="✓" if done else str(i + 1),
                bg=colour,
                fg="white",
                font=(FONT, 10, "bold"),
                width=3,
                pady=2,
            )
            dot.pack()
            ttk.Label(
                cell,
                text=title,
                style="Small.TLabel",
                foreground=TEXT if i == step else MUTED,
            ).pack(pady=(4, 0))

    def render_setup(self, step: int) -> None:
        if step == 0 and self._key_service is not None:
            self.render_key_help(self._key_service)  # needs the whole window
            return
        ttk.Label(
            self.body,
            text="Welcome! Three quick steps and you're done.",
            font=(FONT, 12, "bold"),
        ).pack(anchor="w", padx=16, pady=(0, 10))
        self.render_stepper(step)
        (self.render_key_step, self.render_connect_step, self.render_phone_step)[step]()

    def _back_link(self, card: Card, to_step: int | None, text: str) -> None:
        lbl = ttk.Label(card, text=text, style="Link.TLabel", cursor="hand2")
        lbl.pack(anchor="w", pady=(12, 0))
        lbl.bind("<Button-1>", lambda _e: self.go_to_step(to_step))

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
        card = Card(self.body)
        ttk.Label(card, text="Choose your free AI", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            card,
            text="JARVIS needs an AI key to understand you. Pick one, and the next page shows "
            "how to get it. With both, one takes over when the other is busy.",
            style="Muted.TLabel",
            wraplength=440,
            justify="left",
        ).pack(anchor="w", pady=(4, 10))
        for service, help_ in KEY_HELP.items():
            ttk.Label(card, text=help_.title, style="Card.TLabel", font=(FONT, 11, "bold")).pack(
                anchor="w", pady=(6, 0)
            )
            ttk.Label(
                card, text=help_.summary, style="Muted.TLabel", wraplength=440, justify="left"
            ).pack(anchor="w")
            row = ttk.Frame(card, style="Card.TFrame")
            row.pack(fill="x", pady=(6, 6))
            ttk.Button(
                row,
                text="Change key" if service in saved else f"Use {help_.title}",
                style="TButton" if service in saved else "Primary.TButton",
                command=partial(self.choose_service, service),
            ).pack(side="left")
            if service in saved:
                ttk.Button(row, text="Remove", command=partial(self.remove_key, service)).pack(
                    side="left", padx=(8, 0)
                )
                ttk.Label(row, text="✓ Saved", style="Card.TLabel", foreground=GREEN).pack(
                    side="right"
                )
        self.key_msg = ttk.Label(card, text="", style="Muted.TLabel", wraplength=440)
        self.key_msg.pack(anchor="w")
        if saved:
            self._back_link(card, None, "Done")

    def render_key_help(self, service: str) -> None:
        """Step 1b: how to get this key, and where to paste it."""
        help_ = KEY_HELP[service]
        card = Card(self.body)
        back = ttk.Label(card, text="← Choose another AI", style="Link.TLabel", cursor="hand2")
        back.pack(anchor="w", pady=(0, 8))
        back.bind("<Button-1>", lambda _e: self.choose_service(None))
        ttk.Label(card, text=f"Get a free {help_.title} key", style="Title.TLabel").pack(anchor="w")
        steps = ttk.Frame(card, style="Card.TFrame")
        steps.pack(fill="x", pady=(6, 8))
        for n, text in enumerate(help_.steps, 1):
            ttk.Label(steps, text=f"{n}.", style="Card.TLabel", font=(FONT, 10, "bold")).grid(
                row=n, column=0, sticky="nw", padx=(0, 8), pady=2
            )
            ttk.Label(steps, text=text, style="Card.TLabel", wraplength=410, justify="left").grid(
                row=n, column=1, sticky="w", pady=2
            )
        links = ttk.Frame(card, style="Card.TFrame")
        links.pack(fill="x", pady=(0, 10))
        for name, url in help_.links:
            ttk.Button(links, text=name, command=_open(url)).pack(side="left", padx=(0, 8))
        self.key_entry = ttk.Entry(card, show="•", font=(FONT, 11))
        self.key_entry.pack(fill="x", ipady=2)
        self.key_entry.bind("<Return>", lambda _e: self.save_key())
        self.key_entry.focus_set()
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.key_msg = ttk.Label(row, text="", style="Muted.TLabel", wraplength=300)
        self.key_msg.pack(side="left")
        self.key_btn = ttk.Button(
            row, text="Save key", style="Primary.TButton", command=self.save_key
        )
        self.key_btn.pack(side="right")
        ttk.Label(
            card,
            text=f"{help_.note} The key itself stays in Windows Credential Manager on this PC.",
            style="Muted.TLabel",
            wraplength=440,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

    def render_connect_step(self) -> None:
        card = Card(self.body)
        ttk.Label(card, text="Connect your PC", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            card,
            text="Your phone reaches this PC through Tailscale: a free, private "
            "connection that works from anywhere. Nothing is opened to the internet.\n\n"
            "Press Connect. JARVIS installs Tailscale if needed (click Yes when Windows "
            "asks) and opens a sign-in page. Sign in with Google.",
            style="Muted.TLabel",
            wraplength=440,
            justify="left",
        ).pack(anchor="w", pady=(4, 12))
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x")
        self.conn_btn = ttk.Button(
            row, text="Connect", style="Primary.TButton", command=self.connect
        )
        self.conn_btn.pack(side="left")
        self.conn_status = ttk.Label(
            card, text="", style="Card.TLabel", wraplength=440, justify="left"
        )
        self.conn_status.pack(anchor="w", pady=(12, 0))
        if self.connected:
            self._back_link(card, None, "Cancel: keep the current connection")
        else:
            self._back_link(card, 0, "Back: change AI key")
        if not self.connect_busy and not self.connect_msg:
            self.detect_tailscale()

    def render_phone_step(self) -> None:
        card = Card(self.body)
        ttk.Label(card, text="Pair your phone", style="Title.TLabel").pack(anchor="w")
        steps = ttk.Frame(card, style="Card.TFrame")
        steps.pack(anchor="w", fill="x", pady=(6, 8))
        lines: tuple[tuple[str, str | None, str | None], ...] = (
            ("1. On the phone, install the JARVIS app.", "Download APK", RELEASES_URL),
            (
                "2. Install Tailscale and sign in with the same account.",
                "Play Store",
                TAILSCALE_PLAY_URL,
            ),
            ("3. Open JARVIS on the phone and tap 'Scan QR code'.", None, None),
        )
        for text, link_text, url in lines:
            r = ttk.Frame(steps, style="Card.TFrame")
            r.pack(anchor="w", fill="x", pady=1)
            ttk.Label(r, text=text, style="Card.TLabel").pack(side="left")
            if link_text and url:
                lk = ttk.Label(r, text=link_text, style="Link.TLabel", cursor="hand2")
                lk.pack(side="left", padx=(6, 0))
                lk.bind("<Button-1>", _open(url))
        self.qr = QrPanel(card)
        self.qr.frame.pack(pady=(4, 0))
        self.qr.info_lbl.config(text="")
        ttk.Button(card, text="New code", command=self.pair).pack(pady=(8, 0))
        self._back_link(card, 1, "Back: connection settings")
        self.pair()

    def render_dashboard(self) -> None:
        status = Card(self.body)
        self.dash_title = ttk.Label(status, text="", style="Title.TLabel")
        self.dash_title.pack(anchor="w")
        self.dash_text = ttk.Label(status, text="", style="Muted.TLabel", wraplength=440)
        self.dash_text.pack(anchor="w", pady=(2, 12))
        row = ttk.Frame(status, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="STOP", style="Big.Danger.TButton", command=self.stop).pack(
            side="left", fill="x", expand=True
        )
        self.resume_btn = ttk.Button(row, text="Resume", command=self.resume)
        self.resume_btn.pack(side="left", padx=(10, 0), ipady=8)

        phones = Card(self.body)
        top = ttk.Frame(phones, style="Card.TFrame")
        top.pack(fill="x")
        ttk.Label(top, text="Phones that can control this PC", style="Title.TLabel").pack(
            side="left"
        )
        for d in self.devices:
            device_id, name = str(d["device_id"]), str(d.get("name") or "Phone")
            r = ttk.Frame(phones, style="Card.TFrame")
            r.pack(fill="x", pady=(8, 0))
            ttk.Label(r, text="•  " + name, style="Card.TLabel").pack(side="left")
            ttk.Button(
                r, text="Remove", command=functools.partial(self.revoke, device_id, name)
            ).pack(side="right")
        ttk.Button(phones, text="+ Add another phone", command=self.open_pair_window).pack(
            anchor="w", pady=(12, 0)
        )

        settings = Card(self.body)
        ttk.Label(settings, text="Settings", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            settings,
            text=f"PC address: {self.c.public_url or '-'}",
            style="Muted.TLabel",
            wraplength=440,
        ).pack(anchor="w", pady=(4, 8))
        r = ttk.Frame(settings, style="Card.TFrame")
        r.pack(fill="x")
        ttk.Button(r, text="AI keys", command=lambda: self.go_to_step(0)).pack(side="left")
        ttk.Button(r, text="Reconnect", command=lambda: self.go_to_step(1)).pack(
            side="left", padx=(8, 0)
        )

    def update_dynamic(self) -> None:
        label, colour, sentence = status_view(self.status)
        if not self.status_loaded:
            label, colour = "Starting", "#334155"
        self.pill.config(text=label, bg=colour)
        if self.view and self.view[0] == "dash":
            self.dash_title.config(text={"Ready": "Ready", "Working": "Working…"}.get(label, label))
            self.dash_text.config(text=sentence)
            stopped = self.status is not None and self.status.get("state") == "stopped"
            self.resume_btn.state(["!disabled"] if stopped else ["disabled"])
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
                self.key_msg.config(text=problem, foreground=RED)
                return
            self.go_to_step(None)

        self.in_background(lambda: self.c.save_api_key(key), done)

    def remove_key(self, service: str) -> None:
        name = KEY_HELP[service].title
        if not messagebox.askyesno("JARVIS", f"Remove the {name} key from this PC?"):
            return
        problem = self.c.remove_api_key(service)
        self.render(force=True)
        if problem:
            self.key_msg.config(text=problem, foreground=RED)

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
        win.title("Add a phone")
        win.configure(bg=CARD)
        win.resizable(False, False)
        win.transient(self.root)
        frame = ttk.Frame(win, style="Card.TFrame", padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Scan with the JARVIS phone app", style="Title.TLabel").pack()
        ttk.Label(
            frame,
            text="The phone needs Tailscale signed in to the same account.",
            style="Muted.TLabel",
        ).pack(pady=(2, 8))
        self.pair_qr = QrPanel(frame)
        self.pair_qr.frame.pack()

        def close() -> None:
            self.pair_window = None
            self.pair_qr = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", close)
        ttk.Button(frame, text="Close", command=close).pack(pady=(10, 0))
        self.pair_window = win
        self.pair(self.pair_qr)

    def stop(self) -> None:
        self.in_background(self.c.stop, lambda _r: None)

    def resume(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                messagebox.showwarning("JARVIS", "Could not resume yet. Try again in a moment.")

        self.in_background(self.c.resume, done)

    def revoke(self, device_id: str, name: str) -> None:
        if messagebox.askyesno("JARVIS", f"Remove '{name}'? It will no longer control this PC."):
            self.in_background(lambda: self.c.revoke(device_id), lambda _r: self.poll_once())

    # --- periodic refresh ------------------------------------------------------------
    def poll_once(self, then: Callable[[], object] | None = None) -> None:
        def work() -> tuple[Any, Any]:
            return self.c.status(), self.c.devices()

        def done(result: Any) -> None:
            if self.server_failed() and not self._failure_shown:
                self._failure_shown = True
                messagebox.showerror(
                    "JARVIS",
                    "JARVIS's background service stopped. Another copy may be running, "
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
                messagebox.showinfo("JARVIS", "Phone paired. You can now use JARVIS from it.")
        self.devices = devices
        self.devices_loaded = True

    def on_close(self) -> None:
        answer = messagebox.askyesnocancel(
            "JARVIS",
            "Keep JARVIS running in the background so your phone can use this PC?\n\n"
            "Yes: minimize to the taskbar\nNo: quit JARVIS",
        )
        if answer is None:
            return
        if answer:
            self.root.iconify()
            return
        self.runtime.request_exit()
        self.root.after(300, self.root.destroy)


def _already_running(settings: Settings) -> bool:
    import urllib.request

    try:
        url = f"http://127.0.0.1:{settings.port}/v1/healthz"
        with urllib.request.urlopen(url, timeout=2) as resp:
            return bool(resp.status == 200)
    except OSError:
        return False


def _bring_existing_to_front() -> bool:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, "JARVIS")
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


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
        if not _bring_existing_to_front():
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
    window = JarvisWindow(root, Controller(settings, runtime), runtime)
    window.server_failed = lambda: bool(failures) or not server.is_alive()
    if ns.minimized:
        root.iconify()
    root.mainloop()
    runtime.request_exit()
    server.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
