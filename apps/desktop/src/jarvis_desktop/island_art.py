"""One picture of the island: a ball of water.

The graphics chip draws it (assets/water.glsl); PCs without OpenGL get a simpler ball.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis_desktop.island import RGB, SIDE, Look
from jarvis_desktop.water_gl import Painter

if TYPE_CHECKING:
    from PIL import Image

AMBER: RGB = (255, 186, 64)


@dataclass(frozen=True)
class Scene:
    """Everything one picture needs. One unit is a pixel at 96 dpi."""

    scale: float
    middle: tuple[float, float]
    radius: float
    look: Look
    flow: float  # how far the water inside has flowed
    clock: float  # seconds
    voice: float = 0.0  # 0 .. 1: how strongly it vibrates
    busy: float = 0.0  # 0 .. 1: JARVIS works
    touch: tuple[float, float, float] = (0.0, 0.0, 0.0)  # where the mouse stirs it, how much
    pull: tuple[float, float] = (0.0, 0.0)  # which way it is pulled, up to 1 long


def _part(colour: RGB) -> tuple[float, ...]:
    return tuple(c / 255 for c in colour)


def draw(painter: Painter | None, scene: Scene) -> Image.Image:
    """The ball as a picture ("RGBa") with nothing around it."""
    from PIL import Image

    side = round(SIDE * scene.scale)
    if painter is None:
        return _simple(scene, side)
    fine = 2 if scene.scale < 1.75 else 1
    data = painter.paint(
        side,
        side,
        {
            "u_size": (SIDE, SIDE),
            "u_unit": scene.scale * fine,
            "u_middle": scene.middle,
            "u_radius": scene.radius,
            "u_clock": scene.clock,
            "u_time": scene.flow,
            "u_voice": scene.voice,
            "u_busy": scene.busy,
            "u_dense": 0.0,
            "u_touch": scene.touch,
            "u_pull": scene.pull,
            "u_asks": scene.look.asks,
            "u_lit": _part(scene.look.lit),
            "u_deep": _part(scene.look.deep),
        },
        fine,
    )
    return Image.frombuffer("RGBa", (side, side), data, "raw", "BGRa", 0, 1)


def _simple(scene: Scene, side: int) -> Image.Image:
    """Without the graphics chip: discs that get lighter towards the upper left. No shine."""
    from PIL import Image, ImageDraw

    s, look = scene.scale * 2, scene.look
    picture = Image.new("RGBA", (side * 2, side * 2), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    x, y = scene.middle
    whole = scene.radius * (1 + 0.02 * scene.voice * math.sin(scene.clock * 31))
    rim = AMBER if look.asks else look.deep
    for i in range(24):
        by = i / 23
        r = whole * (0.86 - 0.66 * by) if i else whole
        low, high = (rim, look.deep) if i == 0 else (look.deep, look.lit)
        share = 0.35 if i == 0 else 0.55 * by
        ink = tuple(round(p + (q - p) * share) for p, q in zip(low, high, strict=True))
        cx, cy = x - 0.10 * whole * by, y - 0.14 * whole * by
        pen.ellipse([c * s for c in (cx - r, cy - r, cx + r, cy + r)], fill=(*ink, 215))
    return picture.convert("RGBa").reduce(2).crop((0, 0, side, side))
