"""One picture of the island: a ball of water.

The graphics chip draws it (assets/water.glsl). PCs that cannot do that get a recording of the
same water (scripts/record_water.py).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from jarvis_desktop.island import LOOKS, RGB, SIDE, Look, Mode
from jarvis_desktop.water_gl import ASSETS, Painter

if TYPE_CHECKING:
    from PIL import Image

log = logging.getLogger(__name__)

AMBER: RGB = (255, 186, 64)

# The recording: a sheet of pictures for each colour of the water.
RECORDED: tuple[Mode, ...] = ("idle", "waiting", "done", "failed", "stopped")
ACROSS, COLUMNS, PICTURES = 176, 8, 48  # of one picture in pixels, in a row, in all
PACE = 9  # pictures a second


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
        return _recorded(scene, side)
    fine = 2 if scene.scale < 1.75 and not painter.plain else 1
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
    middle = round(scene.middle[1] * scene.scale) * side + round(scene.middle[0] * scene.scale)
    if not corners_clear(data, side, side) or not data[middle * 4 + 3]:
        raise OSError("the graphics driver draws the water wrong")
    picture = Image.frombuffer("RGBa", (side, side), data, "raw", "BGRa", 0, 1)
    if one_colour(picture):
        raise OSError("the graphics driver draws the water white or black")
    return picture


def corners_clear(data: bytes, width: int, height: int) -> bool:
    """Water never reaches the corners of its picture. Some drivers fill all of it with white
    and report no error; that would be a white box on the user's screen."""
    last = (height - 1) * width
    return not any(any(data[i * 4 : i * 4 + 4]) for i in (0, width - 1, last, last + width - 1))


def one_colour(picture: Image.Image) -> bool:
    """Water has a few white shines and dark waves; a driver that miscalculates makes all
    of it white, or black."""
    from PIL import ImageChops

    red, green, blue, alpha = picture.split()
    solid = alpha.point([0] * 128 + [255] * 128)
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue).histogram(solid)
    lightest = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram(solid)
    return max(sum(darkest[245:]), sum(lightest[:3])) > sum(darkest) / 2


@cache
def _sheet(mode: Mode) -> Image.Image | None:
    from PIL import Image

    try:
        with Image.open(ASSETS / f"water_{mode}.webp") as sheet:
            return sheet.convert("RGBa")
    except (OSError, KeyError):  # this Pillow cannot read it
        log.warning("no recording of the water")
        return None


def _recorded(scene: Scene, side: int) -> Image.Image:
    """Without the graphics chip: the picture before and the one after this moment, mixed."""
    from PIL import Image

    look = scene.look

    def unlike(mode: Mode) -> float:
        a, b = LOOKS[mode], look
        colours = zip(a.lit + a.deep, b.lit + b.deep, strict=True)
        return 1000 * abs(a.asks - b.asks) + sum(abs(p - q) for p, q in colours)

    sheet = _sheet(min(RECORDED, key=unlike))
    if sheet is None:
        return _simple(scene, side)
    at = (0.7 * scene.clock + 0.4 * scene.flow) * PACE
    first = int(at)

    def part(n: int) -> Image.Image:
        x, y = n % PICTURES % COLUMNS * ACROSS, n % PICTURES // COLUMNS * ACROSS
        return sheet.crop((x, y, x + ACROSS, y + ACROSS))

    mixed = Image.blend(part(first), part(first + 1), at - first)
    trembles = 1 + 0.035 * scene.voice * math.sin(scene.clock * 31)
    wide = round(scene.radius * scene.scale / 0.38 * trembles)
    picture = Image.new("RGBa", (side, side))
    x, y = (round(c * scene.scale - wide / 2) for c in scene.middle)
    picture.paste(mixed.resize((wide, wide), Image.Resampling.BILINEAR), (x, y))
    return picture


def _simple(scene: Scene, side: int) -> Image.Image:
    """Not even the recording: discs that get lighter towards the upper left. No shine."""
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
