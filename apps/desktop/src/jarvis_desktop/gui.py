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
RED = "#c62828"
GREEN = "#2e7d32"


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


class JarvisWindow:
    def __init__(self, root: tk.Tk, controller: Controller, runtime: Any) -> None:
        self.root = root
        self.c = controller
        self.runtime = runtime
        self.pairing: Pairing | None = None
        self._seen_newest: str | None = None
        root.title("JARVIS")
        root.geometry("460x720")
        root.minsize(420, 600)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        top = ttk.Frame(root)
        top.pack(fill="x", padx=12, pady=4)
        ttk.Label(top, text="JARVIS", font=("Segoe UI", 18, "bold")).pack(side="left")
        self.state_lbl = tk.Label(top, text="Starting…", font=("Segoe UI", 11))
        self.state_lbl.pack(side="right")
        # One line telling the user what to do next (see next_step()).
        self.next_lbl = tk.Label(
            root,
            text="",
            font=("Segoe UI", 11, "bold"),
            fg="#1565c0",
            wraplength=430,
            justify="left",
        )
        self.next_lbl.pack(fill="x", padx=12)

        # 1. Gemini key
        f1 = ttk.LabelFrame(root, text="1. Gemini API key")
        f1.pack(fill="x", padx=12, pady=4)
        self.key_status = ttk.Label(f1, text="")
        self.key_status.pack(anchor="w", padx=8)
        row = ttk.Frame(f1)
        row.pack(fill="x", padx=8, pady=4)
        self.key_entry = ttk.Entry(row, show="•")
        self.key_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Save", command=self.save_key).pack(side="left", padx=4)
        link = ttk.Label(f1, text="Get a free key (aistudio.google.com)", foreground="blue")
        link.pack(anchor="w", padx=8, pady=(0, 6))
        link.bind(
            "<Button-1>", lambda _e: webbrowser.open("https://aistudio.google.com/app/apikey")
        )

        # 2. Connection
        f2 = ttk.LabelFrame(root, text="2. Internet connection (private, via Tailscale)")
        f2.pack(fill="x", padx=12, pady=4)
        self.conn_status = ttk.Label(f2, text="", wraplength=400)
        self.conn_status.pack(anchor="w", padx=8)
        self.conn_btn = ttk.Button(f2, text="Connect", command=self.connect)
        self.conn_btn.pack(anchor="w", padx=8, pady=6)

        # 3. Phone
        f3 = ttk.LabelFrame(root, text="3. Phone")
        f3.pack(fill="both", expand=True, padx=12, pady=4)
        hint = ttk.Label(
            f3,
            text="On the phone: install Tailscale (same account) and the JARVIS app, "
            "then tap 'Scan QR' in JARVIS.",
            wraplength=400,
        )
        hint.pack(anchor="w", padx=8)
        links = ttk.Frame(f3)
        links.pack(anchor="w", padx=8)
        for text, url in (
            ("JARVIS app (APK)", RELEASES_URL),
            (
                "Tailscale (Play Store)",
                "https://play.google.com/store/apps/details?id=com.tailscale.ipn",
            ),
        ):
            lbl = ttk.Label(links, text=text, foreground="blue")
            lbl.pack(side="left", padx=(0, 12))
            lbl.bind("<Button-1>", _opener(url))
        self.pair_btn = ttk.Button(f3, text="Pair a phone", command=self.pair)
        self.pair_btn.pack(anchor="w", padx=8, pady=6)
        self.qr = tk.Canvas(f3, width=232, height=232, bg="white", highlightthickness=0)
        self.qr.pack()
        self.pair_lbl = ttk.Label(f3, text="", font=("Consolas", 12))
        self.pair_lbl.pack()
        ttk.Label(f3, text="Paired phones:").pack(anchor="w", padx=8)
        self.devices_box = ttk.Frame(f3)
        self.devices_box.pack(fill="x", padx=8)

        # Stop / resume
        f4 = ttk.Frame(root)
        f4.pack(fill="x", padx=12, pady=4)
        tk.Button(
            f4, text="STOP", bg=RED, fg="white", font=("Segoe UI", 14, "bold"), command=self.stop
        ).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(f4, text="Resume", command=self.resume).pack(side="left")
        ttk.Label(
            root,
            text="Keep this window open (minimize is fine). Emergency stop: Ctrl+Alt+Shift+S",
            wraplength=430,
            foreground="#555",
        ).pack(padx=12, pady=4)

        self.refresh_static()
        self.root.after(500, self.poll)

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
        self.root.after(0, lambda: self.conn_status.config(text=text))

    def refresh_static(self) -> None:
        if self.c.has_api_key():
            self.key_status.config(text="✓ Key saved (stored in Windows Credential Manager)")
        else:
            self.key_status.config(text="Paste your key and press Save.")
        url = self.c.public_url
        self.conn_status.config(
            text=f"✓ Phone address: {url}" if url else "Not connected yet. Press Connect."
        )

    # --- actions -----------------------------------------------------------------
    def save_key(self) -> None:
        key = self.key_entry.get()
        self.key_entry.delete(0, "end")
        err = self.c.save_api_key(key)
        if err:
            messagebox.showerror("JARVIS", err)
        self.refresh_static()

    def connect(self) -> None:
        from jarvis_desktop.connect import connect

        self.conn_btn.state(["disabled"])

        def done(result: Any) -> None:
            self.conn_btn.state(["!disabled"])
            if isinstance(result, Exception):
                self.conn_status.config(text="Something went wrong. Press Connect to retry.")
                return
            if result.hostname:
                self.c.set_public_hostname(result.hostname)
            if result.ok:
                self.refresh_static()
            else:
                self.conn_status.config(text=result.message)

        self.in_background(lambda: connect(self.c.settings.port, self.report), done)

    def pair(self) -> None:
        if not self.c.public_url:
            messagebox.showinfo("JARVIS", "Connect first (step 2), then pair the phone.")
            return

        def done(result: Any) -> None:
            if isinstance(result, Exception):
                messagebox.showerror("JARVIS", "Could not start pairing.")
                return
            self.pairing = result
            self.draw_qr(result.link or "")

        self.in_background(self.c.start_pairing, done)

    def draw_qr(self, text: str) -> None:
        self.qr.delete("all")
        if not text:
            return
        m = qr_matrix(text)
        size = int(self.qr["width"])
        cell = max(1, size // len(m))
        off = (size - cell * len(m)) // 2
        for y, row in enumerate(m):
            for x, dark in enumerate(row):
                if dark:
                    self.qr.create_rectangle(
                        off + x * cell,
                        off + y * cell,
                        off + (x + 1) * cell,
                        off + (y + 1) * cell,
                        fill="black",
                        width=0,
                    )

    def stop(self) -> None:
        self.in_background(self.c.stop, lambda _r: None)

    def resume(self) -> None:
        def done(ok: Any) -> None:
            if ok is not True:
                messagebox.showwarning("JARVIS", "Could not resume yet. Try again in a moment.")

        self.in_background(self.c.resume, done)

    def revoke(self, device_id: str, name: str) -> None:
        if messagebox.askyesno("JARVIS", f"Remove '{name}'? It will no longer control this PC."):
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
            self.show_pairing_countdown()
            self.root.after(2000, self.poll)

        self.in_background(work, done)

    def show_status(self, status: dict[str, Any] | None) -> None:
        if status is None:
            self.state_lbl.config(text="● Not running", fg=RED)
        elif status.get("state") == "stopped":
            self.state_lbl.config(text="● Stopped", fg=RED)
        else:
            task = status.get("active_task")
            text = "● Working on a task" if task else "● Ready"
            self.state_lbl.config(text=text, fg=GREEN)

    def show_devices(self, devices: list[dict[str, Any]]) -> None:
        self.next_lbl.config(
            text=next_step(self.c.has_api_key(), self.c.public_url is not None, bool(devices))
        )
        for w in self.devices_box.winfo_children():
            w.destroy()
        if not devices:
            ttk.Label(self.devices_box, text="(none)").pack(anchor="w")
        for d in devices:
            device_id, name = str(d["device_id"]), str(d.get("name"))
            row = ttk.Frame(self.devices_box)
            row.pack(fill="x")
            ttk.Label(row, text=name).pack(side="left")
            ttk.Button(
                row, text="Remove", command=functools.partial(self.revoke, device_id, name)
            ).pack(side="right")
        if self.pairing is not None and devices:
            # A phone paired while the code was showing: hide the QR.
            newest = max(str(d.get("created_at") or "") for d in devices)
            if newest and self._seen_newest not in (None, newest):
                self.pairing = None
                self.qr.delete("all")
                self.pair_lbl.config(text="✓ Phone paired")
            self._seen_newest = newest

    def show_pairing_countdown(self) -> None:
        p = self.pairing
        if p is None:
            return
        left = int(p.expires_at - time.monotonic())
        if left <= 0:
            self.pairing = None
            self.qr.delete("all")
            self.pair_lbl.config(text="Code expired. Press 'Pair a phone' again.")
        else:
            self.pair_lbl.config(text=f"Code {p.code}   ({left // 60}:{left % 60:02d})")

    def on_close(self) -> None:
        if messagebox.askyesno(
            "JARVIS", "Close JARVIS? Your phone will not be able to use the PC."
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
