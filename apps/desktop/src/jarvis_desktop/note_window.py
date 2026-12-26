"""Puts the note under the water ball.

Like the ball it never takes the keyboard focus: the program the user works in stays in
front, which an OK depends on (an approved step does not run when the window in front has
changed). It is left out of screen pictures, so the AI does not see it.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import ctypes
import io
import logging
import sys
import time
import tkinter as tk
from collections.abc import Callable
from ctypes import wintypes
from functools import partial
from tkinter import ttk
from typing import Any

from PIL import Image, ImageDraw

from jarvis_desktop import window_kit as kit
from jarvis_desktop.island import LARGE, TOP
from jarvis_desktop.island_window import (
    _GWL_EXSTYLE,
    _NOACTIVATE,
    _NOMOVE_NOSIZE_NOACTIVATE,
    _TOOLWINDOW,
    THROUGH_SECONDS,
    _user32,
    leave_out_of_pictures,
)
from jarvis_desktop.note import Action, Note, time_left
from jarvis_desktop.window_kit import px

log = logging.getLogger(__name__)

WIDTH = 392
GAP = 10  # below the ball
ARMED_SECONDS = 0.6  # a note that appears under the mouse must not take that click
PICTURE = (344, 130)


_MOUSEACTIVATE, _STAY_BEHIND = 0x0021, 3


def _stay_behind() -> tuple[Any, Any]:
    """Tk answers Windows that a click brings its window to the front. This answers no."""
    if sys.platform != "win32":
        raise OSError("Windows only")
    shell = ctypes.WinDLL("comctl32")
    word = ctypes.c_size_t
    procedure = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, word, ctypes.c_ssize_t, word, word
    )
    shell.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, word, ctypes.c_ssize_t)
    shell.DefSubclassProc.restype = ctypes.c_ssize_t
    shell.SetWindowSubclass.argtypes = (wintypes.HWND, procedure, word, word)

    def answer(hwnd: Any, message: int, w: int, detail: int, _id: int, _ref: int) -> int:
        if message == _MOUSEACTIVATE:
            return _STAY_BEHIND
        return int(shell.DefSubclassProc(hwnd, message, w, detail))

    return shell, procedure(answer)


# Windows calls it as long as a note exists, so it is never thrown away.
_shell: Any
_answer: Any
_shell, _answer = _stay_behind() if sys.platform == "win32" else (None, None)


class NoteWindow:
    def __init__(self, root: tk.Misc, act: Callable[[Action, str | None], None]) -> None:
        self._act = act
        self._note: Note | None = None
        self._since = 0.0  # this note
        self._seen = 0.0  # this note in sight, without a break
        self._through_until = 0.0
        self._front = 0  # the window the user works in
        self._shown = False
        self._buttons: list[ttk.Button] = []
        self._clock: ttk.Label | None = None
        self._picture: tk.PhotoImage | None = None

        self.top = tk.Toplevel(root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.title("")  # nothing to find by name
        self.top.configure(
            bg=kit.CARD, highlightthickness=1, highlightbackground=kit.BORDER_HI, takefocus=False
        )
        self.top.update_idletasks()
        self.hwnd = 0
        self._style()

    def _style(self) -> None:
        self.hwnd = int(self.top.wm_frame(), 16)
        style = _user32.GetWindowLongW(self.hwnd, _GWL_EXSTYLE) | _TOOLWINDOW | _NOACTIVATE
        _user32.SetWindowLongW(self.hwnd, _GWL_EXSTYLE, ctypes.c_long(style).value)
        leave_out_of_pictures(self.hwnd)
        _shell.SetWindowSubclass(self.hwnd, _answer, 1, 0)  # again is the same as once
        kit.round_corners(self.top, kit.BORDER_HI)

    # --- for the agent's thread --------------------------------------------------------
    def let_through(self, x: int, y: int) -> None:
        """JARVIS is about to use the mouse here: it means what is underneath."""
        r = wintypes.RECT()
        if not self._shown or not _user32.GetWindowRect(self.hwnd, ctypes.byref(r)):
            return
        if r.left <= x < r.right and r.top <= y < r.bottom:
            self._through_until = time.monotonic() + THROUGH_SECONDS
            _user32.ShowWindow(self.hwnd, 0)

    # --- the window's thread -----------------------------------------------------------
    def show(self, note: Note | None, approval: dict[str, Any] | None = None) -> None:
        """Called again and again with what it should say now."""
        now = time.monotonic()
        if note != self._note:
            self._note, self._since, self._seen = note, now, now
            if note is not None:
                self._fill(note, approval)
        old = note is not None and note.seconds is not None and now - self._since > note.seconds
        if note is None or old:
            self._hide()
            return
        if self._clock is not None and approval is not None:
            self._clock.config(text=time_left(approval))
        if now < self._through_until:
            return
        self._remember_front()
        if not self._shown or self._through_until:
            self._through_until = 0.0
            self._appear()
            self._shown, self._seen = True, now
        elif now - self._seen > ARMED_SECONDS:
            for b in self._buttons:
                if b.instate(["disabled"]):
                    b.state(["!disabled"])
        self._to_top()

    def _appear(self) -> None:
        self.top.deiconify()
        self._style()

    def _to_top(self) -> None:
        _user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, _NOMOVE_NOSIZE_NOACTIVATE)

    def _remember_front(self) -> None:
        front = int(_user32.GetForegroundWindow() or 0)
        if front and front != self.hwnd:
            self._front = front

    def _back_to_front(self) -> None:
        """Should the click have brought the note to the front, the program the user works in
        comes back first: the step is approved for that window."""
        if self._front and int(_user32.GetForegroundWindow() or 0) == self.hwnd:
            _user32.SetForegroundWindow(self._front)

    def _place(self) -> tuple[int, int]:
        """Its left and top on the screen."""
        x = (self.top.winfo_screenwidth() - px(WIDTH)) // 2
        return x, px(TOP + LARGE + GAP)

    def _hide(self) -> None:
        if self._shown:
            self._shown = False
            self.top.withdraw()

    def _fill(self, note: Note, approval: dict[str, Any] | None) -> None:
        for old in self.top.winfo_children():
            old.destroy()
        self._buttons, self._clock, self._picture = [], None, None
        page = ttk.Frame(self.top, style="Card.TFrame", padding=(px(20), px(14), px(20), px(16)))
        page.pack(fill="both", expand=True)
        wide = px(WIDTH - 44)

        def words(text: str, style: str, above: int = 0, **more: Any) -> ttk.Label:
            label = ttk.Label(
                page, text=text, style=style, wraplength=wide, justify=kit.start(), **more
            )
            label.pack(anchor="w", pady=(px(above), 0))
            return label

        head = ttk.Frame(page, style="Card.TFrame")
        head.pack(fill="x")
        colour = kit.AMBER if note.asks else kit.MUTED
        ttk.Label(head, text=note.title, style="Card.Muted.TLabel", foreground=colour).pack(
            side="left"
        )
        if approval is not None and note.approval:
            self._clock = ttk.Label(
                head, text=time_left(approval), style="Card.Muted.TLabel", foreground=colour
            )
            self._clock.pack(side="right")
        end = [b for b in note.buttons if b[1] == "end"]  # beside the title, out of the way
        for text, action, look in end:
            kit.button(
                head, text, partial(self._press, action, None), look, padding=0, takefocus=False
            ).pack(side="right")
        if note.heard:
            words(f"“{note.heard}”", "Card.Text.TLabel", 4)
        if note.text:
            words(note.text, "Card.Name.TLabel", 4, font=kit.font(11, True))
        for line in note.small:
            words(line, "Card.Text.TLabel", 6)
        if note.approval and not (approval or {}).get("scope"):
            self._preview(page, (approval or {}).get("preview"))
        if note.exact:
            words(note.exact, "Card.Mono.TLabel", 8)
        if others := [b for b in note.buttons if b not in end]:
            row = ttk.Frame(page, style="Card.TFrame")
            row.pack(anchor="e", pady=(px(12), 0))
            for n, (text, action, look) in enumerate(others):
                press = partial(self._press, action, note.approval)
                b = kit.button(row, text, press, look, takefocus=False)
                b.pack(side="left", padx=(px(8) if n else 0, 0))
                if note.approval:
                    b.state(["disabled"])
                    self._buttons.append(b)
        self.top.update_idletasks()
        high = self.top.winfo_reqheight()
        x, y = self._place()
        self.top.geometry(f"{px(WIDTH)}x{high}+{x}+{y}")

    def _preview(self, page: ttk.Frame, preview: dict[str, Any] | None) -> None:
        """The spot JARVIS will click, with a red circle."""
        if not preview:
            return
        try:
            data = io.BytesIO(base64.b64decode(preview["image_base64"]))
            picture = Image.open(data).convert("RGB")
            x, y = float(preview["point_x"]), float(preview["point_y"])
        except (KeyError, ValueError, OSError, binascii.Error):
            log.debug("no picture of the spot")
            return
        size = min(px(PICTURE[0]) / picture.width, px(PICTURE[1]) / picture.height, 1.0)
        picture = picture.resize((round(picture.width * size), round(picture.height * size)))
        r = px(11)
        ImageDraw.Draw(picture).ellipse(
            (x * size - r, y * size - r, x * size + r, y * size + r), outline=kit.RED, width=px(3)
        )
        data = io.BytesIO()
        picture.save(data, "PNG")
        self._picture = tk.PhotoImage(master=page, data=base64.b64encode(data.getvalue()))
        ttk.Label(page, image=self._picture, style="Card.TLabel").pack(anchor="w", pady=(px(8), 0))

    def _press(self, action: Action, approval: str | None) -> None:
        for b in self._buttons:
            b.state(["disabled"])
        self._buttons = []
        self._back_to_front()
        self._act(action, approval)

    def close(self) -> None:
        with contextlib.suppress(tk.TclError):
            self.top.destroy()
