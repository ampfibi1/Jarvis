"""The JARVIS window (JARVIS.exe): everything a non-technical user needs.

1. Paste the Gemini API key.
2. Connect (sets up Tailscale so the phone can reach this PC from anywhere).
3. Pair a phone by scanning a QR code.
Plus STOP / Resume and the list of paired phones.

The agent runs in a background thread of this process; the window talks to it
through the loopback API (see controller.py). Closing the window stops JARVIS.
"""

from __future__ import annotations

import argparse
import functools
import logging
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.controller import Controller, Pairing, qr_matrix
from jarvis_desktop.logging_setup import configure_logging

log = logging.getLogger("jarvis_desktop")

RELEASES_URL = "https://github.com/ampfibi1/Jarvis/releases/latest"
TAILSCALE_ANDROID_URL = "https://play.google.com/store/apps/details?id=com.tailscale.ipn"
GEMINI_KEY_URL = "https://aistudio.google.com/app/apikey"

# Palette: calm neutrals, one accent, clear success/danger.
BG = "#f3f5f9"
CARD = "#ffffff"
BORDER = "#e2e6ee"
TEXT = "#111827"
MUTED = "#6b7280"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
GREEN = "#16a34a"
GREEN_BG = "#dcfce7"
RED = "#dc2626"
RED_DARK = "#b91c1c"
RED_BG = "#fee2e2"
AMBER = "#b45309"
AMBER_BG = "#fef3c7"
FONT = "Segoe UI"

REMOTE_CHECK_EVERY_S = 15.0


def _redirect_stdio(data_dir: Path) -> None:
    """Windowed builds have no console: send output to a log file instead."""
    if sys.stderr is None or sys.stdout is None:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stream = open(logs / "jarvis-window.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def next_step(has_key: bool, connected: bool, has_phone: bool) -> str:
    if not has_key:
        return "Next: get a free Gemini key and paste it in step 1."
    if not connected:
        return "Next: press Connect in step 2 and follow the browser."
    if not has_phone:
        return (
            "Next: on your phone install Tailscale (same account) and the JARVIS app, "
            "then press 'Pair a phone' here and scan the QR code."
        )
    return "✓ All set. Give JARVIS instructions from your phone."


def _opener(url: str) -> Callable[[Any], None]:
    def handler(_event: Any) -> None:
        webbrowser.open(url)

    return handler


class StepCard(tk.Frame):
    """A white card with a numbered badge, a title and a one-line status."""

    def __init__(self, parent: tk.Misc, number: int, title: str, pad: int) -> None:
        super().__init__(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        self.number = number
        head = tk.Frame(self, bg=CARD)
        head.pack(fill="x", padx=pad, pady=(pad, 0))
        self.badge = tk.Label(
            head, text=str(number), width=2, font=(FONT, 10, "bold"), bg=BORDER, fg=TEXT
        )
        self.badge.pack(side="left")
        tk.Label(head, text=title, font=(FONT, 12, "bold"), bg=CARD, fg=TEXT).pack(
            side="left", padx=(pad // 2, 0)
        )
        self.status = tk.Label(
            self, text="", font=(FONT, 10), bg=CARD, fg=MUTED, justify="left", anchor="w"
        )
        self.status.pack(fill="x", padx=pad, pady=(pad // 3, 0))
        self.status.bind(
            "<Configure>", lambda e: self.status.config(wraplength=max(100, e.width - 4))
        )
        self.body = tk.Frame(self, bg=CARD)
        self.body.pack(fill="x", padx=pad, pady=(pad // 2, pad))

    def set_done(self, done: bool) -> None:
        if done:
            self.badge.config(text="✓", bg=GREEN, fg="white")
        else:
            self.badge.config(text=str(self.number), bg=BORDER, fg=TEXT)

    def set_status(self, text: str, tone: str = "muted") -> None:
        color = {"muted": MUTED, "ok": GREEN, "warn": AMBER, "bad": RED}.get(tone, MUTED)
        self.status.config(text=text, fg=color)


def _link(parent: tk.Misc, text: str, url: str) -> tk.Label:
    lbl = tk.Label(
        parent, text=text, font=(FONT, 10, "underline"), fg=ACCENT, bg=CARD, cursor="hand2"
    )
    lbl.bind("<Button-1>", _opener(url))
    return lbl


def _style(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    base: dict[str, Any] = {
        "font": (FONT, 10),
        "padding": (12, 6),
        "borderwidth": 0,
        "focusthickness": 0,
    }
    style.configure("TButton", background="#e8ecf3", foreground=TEXT, **base)
    style.map(
        "TButton",
        background=[("disabled", "#f1f3f7"), ("active", "#dde3ee")],
        foreground=[("disabled", "#9ca3af")],
    )
    style.configure("Primary.TButton", background=ACCENT, foreground="white", **base)
    style.map(
        "Primary.TButton",
        background=[("disabled", "#93b4f5"), ("active", ACCENT_DARK)],
        foreground=[("disabled", "white")],
    )
    style.configure(
        "Stop.TButton",
        background=RED,
        foreground="white",
        font=(FONT, 13, "bold"),
        padding=(12, 10),
        borderwidth=0,
    )
    style.map("Stop.TButton", background=[("active", RED_DARK)])
    style.configure("Link.TButton", background=CARD, foreground=RED, **base)
    style.map("Link.TButton", background=[("active", RED_BG)])
    style.configure(
        "TEntry",
        fieldbackground="white",
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=6,
    )


class PairDialog:
    """Modal-ish window with the QR code; closes itself when a phone pairs."""

    def __init__(self, owner: JarvisWindow, pairing: Pairing) -> None:
        self.owner = owner
        self.pairing = pairing
        s = owner.scale
        self.top = tk.Toplevel(owner.root, bg=CARD)
        self.top.title("Pair a phone")
        self.top.resizable(False, False)
        self.top.transient(owner.root)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        pad = int(20 * s)
        tk.Label(
            self.top, text="Scan with the JARVIS app", font=(FONT, 14, "bold"), bg=CARD, fg=TEXT
        ).pack(padx=pad, pady=(pad, 4))
        tk.Label(
            self.top,
            text="Open JARVIS on your phone and tap 'Scan QR code'.\n"
            "Tailscale must be on and signed in on the phone.",
            font=(FONT, 10),
            bg=CARD,
            fg=MUTED,
            justify="center",
        ).pack(padx=pad)
        size = int(260 * s)
        self.canvas = tk.Canvas(self.top, width=size, height=size, bg="white", highlightthickness=0)
        self.canvas.pack(padx=pad, pady=int(12 * s))
        draw_qr(self.canvas, pairing.link or "")
        self.code_lbl = tk.Label(self.top, text="", font=("Consolas", 13, "bold"), bg=CARD, fg=TEXT)
        self.code_lbl.pack()
        self.hint = tk.Label(self.top, text="", font=(FONT, 9), bg=CARD, fg=MUTED)
        self.hint.pack(pady=(2, 0))
        ttk.Button(self.top, text="Close", command=self.close).pack(pady=(int(10 * s), pad))
        self.tick()

    def tick(self) -> None:
        if not self.top.winfo_exists():
            return
        left = int(self.pairing.expires_at - time.monotonic())
        if left <= 0:
            self.canvas.delete("all")
            self.code_lbl.config(text="Code expired", fg=RED)
            self.hint.config(text="Close this and press 'Pair a phone' again.")
            return
        self.code_lbl.config(text=f"Code  {self.pairing.code}")
        self.hint.config(text=f"Expires in {left // 60}:{left % 60:02d}")
        self.top.after(1000, self.tick)

    def paired(self) -> None:
        self.canvas.delete("all")
        self.canvas.create_text(
            int(self.canvas["width"]) // 2,
            int(self.canvas["height"]) // 2,
            text="✓\nPhone paired",
            font=(FONT, 18, "bold"),
            fill=GREEN,
            justify="center",
        )
        self.code_lbl.config(text="")
        self.hint.config(text="You can close this window.")
        self.top.after(2500, self.close)

    def close(self) -> None:
        if self.owner.pair_dialog is self:
            self.owner.pair_dialog = None
        if self.top.winfo_exists():
            self.top.destroy()


def draw_qr(canvas: tk.Canvas, text: str) -> None:
    canvas.delete("all")
    if not text:
        return
    m = qr_matrix(text)
    size = int(canvas["width"])
    cell = max(1, size // len(m))
    off = (size - cell * len(m)) // 2
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                canvas.create_rectangle(
                    off + x * cell,
                    off + y * cell,
                    off + (x + 1) * cell,
                    off + (y + 1) * cell,
                    fill="black",
                    width=0,
                )


class JarvisWindow:
    def __init__(self, root: tk.Tk, controller: Controller, runtime: Any) -> None:
        self.root = root
        self.c = controller
        self.runtime = runtime
        self.pair_dialog: PairDialog | None = None
        self._known_devices: set[str] | None = None
        self._has_phone = False
        self._connecting = False
        self._remote: Any = None  # connect.RemoteStatus once checked
        self._remote_checked_at = 0.0
        self._remote_checking = False
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        s = self.scale
        pad = int(16 * s)

        _style(root)
        root.title("JARVIS")
        root.configure(bg=BG)
        root.geometry(f"{int(480 * s)}x{int(700 * s)}")
        root.minsize(int(440 * s), int(600 * s))
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Header: name + live state pill
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=pad, pady=(pad, int(4 * s)))
        title = tk.Frame(top, bg=BG)
        title.pack(side="left")
        tk.Label(title, text="JARVIS", font=(FONT, 20, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(
            title, text="Control this PC from your phone", font=(FONT, 10), bg=BG, fg=MUTED
        ).pack(anchor="w")
        self.state_lbl = tk.Label(
            top,
            text="  Starting…  ",
            font=(FONT, 10, "bold"),
            bg=BORDER,
            fg=MUTED,
            padx=int(8 * s),
            pady=int(3 * s),
        )
        self.state_lbl.pack(side="right", anchor="n", pady=int(6 * s))

        # What to do next
        self.next_lbl = tk.Label(
            root,
            text="",
            font=(FONT, 10, "bold"),
            bg="#e0ebff",
            fg=ACCENT_DARK,
            justify="left",
            anchor="w",
            padx=int(12 * s),
            pady=int(8 * s),
        )
        self.next_lbl.pack(fill="x", padx=pad, pady=(int(8 * s), int(4 * s)))
        self.next_lbl.bind(
            "<Configure>",
            lambda e: self.next_lbl.config(wraplength=max(100, e.width - int(24 * s))),
        )

        content = tk.Frame(root, bg=BG)
        content.pack(fill="both", expand=True, padx=pad)
        gap = int(10 * s)

        # 1. Gemini key
        self.card1 = StepCard(content, 1, "Gemini API key", pad)
        self.card1.pack(fill="x", pady=(gap // 2, gap // 2))
        self.key_row = tk.Frame(self.card1.body, bg=CARD)
        self.key_entry = ttk.Entry(self.key_row, show="•", font=(FONT, 10))
        self.key_entry.pack(side="left", fill="x", expand=True)
        self.key_entry.bind("<Return>", lambda _e: self.save_key())
        ttk.Button(self.key_row, text="Save", style="Primary.TButton", command=self.save_key).pack(
            side="left", padx=(int(6 * s), 0)
        )
        self.key_link = _link(
            self.card1.body, "Get a free key at aistudio.google.com", GEMINI_KEY_URL
        )
        self.key_change = ttk.Button(
            self.card1.body, text="Change key", command=self.show_key_entry
        )

        # 2. Connection
        self.card2 = StepCard(content, 2, "Phone access (private, via Tailscale)", pad)
        self.card2.pack(fill="x", pady=gap // 2)
        row2 = tk.Frame(self.card2.body, bg=CARD)
        row2.pack(fill="x")
        self.conn_btn = ttk.Button(
            row2, text="Connect", style="Primary.TButton", command=self.connect
        )
        self.conn_btn.pack(side="left")
        self.copy_btn = ttk.Button(row2, text="Copy address", command=self.copy_address)

        # 3. Phone
        self.card3 = StepCard(content, 3, "Pair your phone", pad)
        self.card3.pack(fill="x", pady=gap // 2)
        links = tk.Frame(self.card3.body, bg=CARD)
        links.pack(fill="x", pady=(0, int(8 * s)))
        tk.Label(links, text="Install on the phone:", font=(FONT, 10), bg=CARD, fg=MUTED).pack(
            side="left"
        )
        _link(links, "Tailscale", TAILSCALE_ANDROID_URL).pack(side="left", padx=(6, 0))
        tk.Label(links, text="and", font=(FONT, 10), bg=CARD, fg=MUTED).pack(side="left", padx=4)
        _link(links, "JARVIS app", RELEASES_URL).pack(side="left")
        self.pair_btn = ttk.Button(
            self.card3.body, text="Pair a phone", style="Primary.TButton", command=self.pair
        )
        self.pair_btn.pack(anchor="w")
        self.devices_box = tk.Frame(self.card3.body, bg=CARD)
        self.devices_box.pack(fill="x", pady=(int(8 * s), 0))

        # Footer: stop / resume
        foot = tk.Frame(root, bg=BG)
        foot.pack(fill="x", side="bottom", padx=pad, pady=(int(4 * s), pad))
        btns = tk.Frame(foot, bg=BG)
        btns.pack(fill="x")
        ttk.Button(btns, text="STOP", style="Stop.TButton", command=self.stop).pack(
            side="left", fill="x", expand=True, padx=(0, int(8 * s))
        )
        self.resume_btn = ttk.Button(btns, text="Resume", command=self.resume)
        self.resume_btn.pack(side="left", fill="y")
        hint = tk.Label(
            foot,
            text="Emergency stop from anywhere: Ctrl+Alt+Shift+S\n"
            "Keep JARVIS running in the background (minimize is fine).",
            font=(FONT, 9),
            bg=BG,
            fg=MUTED,
            justify="center",
        )
        hint.pack(pady=(int(8 * s), 0))

        self.refresh_static()
        self.root.after(300, self.poll)

    # --- helpers -----------------------------------------------------------------
    def in_background(self, work: Callable[[], Any], done: Callable[[Any], None]) -> None:
        def runner() -> None:
            try:
                result = work()
            except Exception as e:  # shown to the user, never crashes the window
                log.exception("background action failed")
                result = e
            self.root.after(0, lambda: done(result))

        threading.Thread(target=runner, daemon=True).start()

    def report(self, text: str) -> None:
        self.root.after(0, lambda: self.card2.set_status(text, "muted"))

    @property
    def connected(self) -> bool:
        r = self._remote
        return bool(r is not None and r.serving and self.c.public_url)

    def show_key_entry(self) -> None:
        self.key_change.pack_forget()
        self.key_row.pack(fill="x")
        self.key_link.pack(anchor="w", pady=(int(6 * self.scale), 0))
        self.key_entry.focus_set()

    def refresh_static(self) -> None:
        has_key = self.c.has_api_key()
        self.card1.set_done(has_key)
        if has_key:
            self.card1.set_status("Saved securely in Windows Credential Manager.", "ok")
            if not self.key_row.winfo_ismapped():
                self.key_row.pack_forget()
                self.key_link.pack_forget()
                self.key_change.pack(anchor="w")
        else:
            self.card1.set_status(
                "Paste your key and press Save. JARVIS uses it to "
                "understand your voice and plan tasks."
            )
            self.key_change.pack_forget()
            self.show_key_entry()
        self.refresh_connection()
        self.refresh_next()

    def refresh_connection(self) -> None:
        if self._connecting:
            return
        r, url = self._remote, self.c.public_url
        self.card2.set_done(self.connected)
        self.copy_btn.pack_forget()
        if r is None:
            self.card2.set_status("Checking…")
        elif not r.installed:
            self.card2.set_status(
                "Tailscale is not installed. Press Connect: JARVIS "
                "installs it and walks you through sign-in."
            )
        elif not r.hostname:
            self.card2.set_status(
                "Tailscale is installed but not signed in. Press Connect.", "warn"
            )
        elif not r.serving:
            self.card2.set_status(
                "Signed in to Tailscale, but phone access is off. Press Connect to turn it on.",
                "warn",
            )
        else:
            self.card2.set_status(f"Ready. Phone address: {url}", "ok")
            self.copy_btn.pack(side="left", padx=(int(6 * self.scale), 0))
        self.conn_btn.config(text="Reconnect" if self.connected else "Connect")

    def refresh_next(self) -> None:
        self.next_lbl.config(text=next_step(self.c.has_api_key(), self.connected, self._has_phone))
        self.card3.set_done(self._has_phone)
        self.card3.set_status(
            "Paired. Speak or type instructions in the JARVIS app."
            if self._has_phone
            else "Scan a QR code with the JARVIS app to pair.",
            "ok" if self._has_phone else "muted",
        )

    def check_remote(self, force: bool = False) -> None:
        if self._remote_checking or self._connecting:
            return
        if not force and time.monotonic() - self._remote_checked_at < REMOTE_CHECK_EVERY_S:
            return
        from jarvis_desktop.connect import remote_status

        self._remote_checking = True

        def done(result: Any) -> None:
            self._remote_checking = False
            self._remote_checked_at = time.monotonic()
            if isinstance(result, Exception):
                return
            self._remote = result
            if (
                result.hostname
                and result.serving
                and result.hostname != ((self.c.public_url or "").removeprefix("https://"))
            ):
                self.c.set_public_hostname(result.hostname)
            self.refresh_connection()
            self.refresh_next()

        self.in_background(lambda: remote_status(self.c.settings.port), done)

    # --- actions -----------------------------------------------------------------
    def save_key(self) -> None:
        key = self.key_entry.get()
        self.key_entry.delete(0, "end")
        err = self.c.save_api_key(key)
        if err:
            messagebox.showerror("JARVIS", err, parent=self.root)
        else:
            self.key_row.pack_forget()
            self.key_link.pack_forget()
        self.refresh_static()

    def copy_address(self) -> None:
        url = self.c.public_url
        if url:
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
            self.card2.set_status(f"Copied {url}", "ok")

    def connect(self) -> None:
        from jarvis_desktop.connect import connect

        self._connecting = True
        self.conn_btn.state(["disabled"])
        self.card2.set_status("Working… follow any browser page or Windows prompt.")

        def done(result: Any) -> None:
            self._connecting = False
            self.conn_btn.state(["!disabled"])
            if isinstance(result, Exception):
                self.card2.set_status("Something went wrong. Press Connect to retry.", "bad")
                return
            if result.hostname and result.ok:
                self.c.set_public_hostname(result.hostname)
            if result.ok:
                self.check_remote(force=True)
            else:
                self.card2.set_status(result.message, "bad")
                self._remote_checked_at = time.monotonic()  # keep the message visible

        self.in_background(lambda: connect(self.c.settings.port, self.report), done)

    def pair(self) -> None:
        if not self.connected:
            messagebox.showinfo(
                "JARVIS",
                "Turn on phone access first (step 2), then pair the phone.",
                parent=self.root,
            )
            return
        if self.pair_dialog is not None:
            self.pair_dialog.top.lift()
            return

        def done(result: Any) -> None:
            if isinstance(result, Exception):
                messagebox.showerror(
                    "JARVIS", "Could not start pairing. Try again.", parent=self.root
                )
                return
            self.pair_dialog = PairDialog(self, result)

        self.in_background(self.c.start_pairing, done)

    def stop(self) -> None:
        self.in_background(self.c.stop, lambda _r: None)

    def resume(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                messagebox.showwarning(
                    "JARVIS", "Could not resume yet. Try again in a moment.", parent=self.root
                )

        self.in_background(self.c.resume, done)

    def revoke(self, device_id: str, name: str) -> None:
        if messagebox.askyesno(
            "JARVIS", f"Remove '{name}'? It will no longer control this PC.", parent=self.root
        ):
            self.in_background(lambda: self.c.revoke(device_id), lambda _r: None)

    # --- periodic refresh ------------------------------------------------------------
    def poll(self) -> None:
        def work() -> tuple[Any, Any]:
            return self.c.status(), self.c.devices()

        def done(result: Any) -> None:
            if not isinstance(result, Exception):
                status, devices = result
                self.show_status(status)
                self.show_devices(devices)
            self.check_remote()
            self.root.after(2000, self.poll)

        self.in_background(work, done)

    def show_status(self, status: dict[str, Any] | None) -> None:
        if status is None:
            self.state_lbl.config(text="●  Not running", bg=RED_BG, fg=RED)
        elif status.get("state") == "stopped":
            self.state_lbl.config(text="●  Stopped", bg=RED_BG, fg=RED)
        elif status.get("active_task"):
            self.state_lbl.config(text="●  Working", bg=AMBER_BG, fg=AMBER)
        else:
            self.state_lbl.config(text="●  Ready", bg=GREEN_BG, fg=GREEN)

    def show_devices(self, devices: list[dict[str, Any]]) -> None:
        ids = {str(d["device_id"]) for d in devices}
        if self._known_devices is not None and ids - self._known_devices and self.pair_dialog:
            self.pair_dialog.paired()
        changed = ids != self._known_devices
        self._known_devices = ids
        self._has_phone = bool(devices)
        self.refresh_next()
        if not changed:
            return
        for w in self.devices_box.winfo_children():
            w.destroy()
        for d in devices:
            device_id, name = str(d["device_id"]), str(d.get("name") or "Phone")
            row = tk.Frame(self.devices_box, bg=CARD)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=f"📱  {name}", font=(FONT, 10), bg=CARD, fg=TEXT).pack(side="left")
            ttk.Button(
                row,
                text="Remove",
                style="Link.TButton",
                command=functools.partial(self.revoke, device_id, name),
            ).pack(side="right")

    def on_close(self) -> None:
        if messagebox.askyesno(
            "JARVIS",
            "Close JARVIS? Your phone will not be able to use the PC.",
            parent=self.root,
        ):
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
    server = threading.Thread(target=runtime.run, name="jarvis-server", daemon=True)
    server.start()

    root = tk.Tk()
    JarvisWindow(root, Controller(settings, runtime), runtime)
    if ns.minimized:
        root.iconify()
    root.mainloop()
    runtime.request_exit()
    server.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
