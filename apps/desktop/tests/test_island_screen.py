"""The ball on a real screen, photographed: is it water, and is there no box around it?

Runs on GitHub's Windows, a PC without a graphics card, and only where
JARVIS_REAL_DESKTOP_TESTS=1 says that windows may be opened. Pictures go to JARVIS_PICTURES.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("JARVIS_REAL_DESKTOP_TESTS") != "1",
    reason="opens windows; set JARVIS_REAL_DESKTOP_TESTS=1",
)

GROUND = (90, 60, 120)  # unlike the water, and neither black nor white


def photograph(monkeypatch, name: str) -> None:
    import tkinter as tk

    from PIL import ImageGrab

    from jarvis_desktop import island_window
    from jarvis_desktop.tools import win32

    win32.set_dpi_awareness()
    monkeypatch.setattr(island_window, "_EXCLUDE_FROM_CAPTURE", 0)  # else it is not in pictures
    monkeypatch.setattr(island_window, "animations_on", lambda: True)  # off on Windows servers
    root = tk.Tk()
    try:
        root.overrideredirect(True)
        root.configure(bg="#{:02x}{:02x}{:02x}".format(*GROUND))
        wide = root.winfo_screenwidth()
        root.geometry(f"800x400+{(wide - 800) // 2}+0")
        root.attributes("-topmost", True)
        root.update()
        ball = island_window.IslandWindow(root, lambda: {"state": "ready"}, lambda: None)
        until = time.monotonic() + 4
        pictures = []
        while time.monotonic() < until:
            root.update()
            time.sleep(0.01)
            if len(pictures) < 2 and time.monotonic() > until - 2 + len(pictures):
                x, y, (w, h) = ball.x, ball.y, ball.size
                pictures.append(ImageGrab.grab((x, y, x + w, y + h)).convert("RGB"))
        assert not ball._broken
        middle_x, middle_y = (round(c * ball.scale) for c in ball._ball[:2])
        ball.close()
    finally:
        root.destroy()
    if folder := os.environ.get("JARVIS_PICTURES"):
        Path(folder).mkdir(parents=True, exist_ok=True)
        pictures[-1].save(Path(folder) / f"{name}.png")
    for picture in pictures:
        w, h = picture.size
        for at in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert picture.getpixel(at) == GROUND, f"a box around the ball: {picture.getpixel(at)}"
        assert picture.getpixel((middle_x, middle_y)) != GROUND, "no ball"
        whites = sum(n for n, colour in picture.getcolors(w * h) or [] if min(colour) > 245)
        assert whites < w * h / 20, "a white ball"
    assert pictures[0].tobytes() != pictures[1].tobytes(), "the water stands still"


def test_the_ball_as_this_pc_draws_it(monkeypatch) -> None:
    photograph(monkeypatch, "ball-as-this-pc-draws-it")


def test_the_ball_without_a_graphics_chip(monkeypatch) -> None:
    from jarvis_desktop import water

    def none(*_args: object) -> object:
        raise OSError("no graphics chip")

    monkeypatch.setattr(water, "Painter", none)
    water.studio.cache_clear()
    try:
        photograph(monkeypatch, "ball-without-graphics-chip")
    finally:
        water.studio.cache_clear()
