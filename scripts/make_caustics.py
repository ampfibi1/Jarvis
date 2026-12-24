"""Draw the net of light that sun makes under water (run once; the outputs are committed).

    python scripts/make_caustics.py

The picture repeats without a seam in both directions. Two copies that slide over each
other look like moving light. Written for the water bar and for the app's buttons.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WIDTH, HEIGHT, CELL = 256, 128, 32


def light(x: float, y: float, dots: dict[tuple[int, int], tuple[float, float]]) -> float:
    # Bend the plane a little: real light lines are curved, not straight.
    x += 5 * math.sin(math.tau * y / HEIGHT * 2) + 3 * math.sin(math.tau * x / WIDTH * 5)
    y += 5 * math.sin(math.tau * x / WIDTH * 3)
    cx, cy = math.floor(x / CELL), math.floor(y / CELL)
    near = sorted(
        math.hypot(
            (cx + i + dots[(cx + i) % (WIDTH // CELL), (cy + j) % (HEIGHT // CELL)][0]) * CELL - x,
            (cy + j + dots[(cx + i) % (WIDTH // CELL), (cy + j) % (HEIGHT // CELL)][1]) * CELL - y,
        )
        for i in (-1, 0, 1, 2)
        for j in (-1, 0, 1, 2)
    )
    # Bright where two cells meet, with a soft fall-off.
    edge = min(1.0, (near[1] - near[0]) / (CELL * 0.62))
    return (1 - edge) ** 2.6


def main() -> None:
    rng = random.Random(7)  # noqa: S311  (only a picture)
    dots = {
        (i, j): (rng.uniform(0.1, 0.9), rng.uniform(0.1, 0.9))
        for i in range(WIDTH // CELL)
        for j in range(HEIGHT // CELL)
    }
    net = Image.new("L", (WIDTH, HEIGHT))
    net.putdata([round(255 * light(x, y, dots)) for y in range(HEIGHT) for x in range(WIDTH)])
    net.save(ROOT / "apps/desktop/src/jarvis_desktop/assets/caustics.png", optimize=True)
    # The app only slides it sideways: fade it in below the surface.
    for y in range(HEIGHT):
        part = min(1.0, y / 40)
        for x in range(WIDTH):
            net.putpixel((x, y), round(net.getpixel((x, y)) * part))
    white = Image.new("L", net.size, 255)
    Image.merge("LA", (white, net)).save(ROOT / "apps/mobile/assets/caustics.png", optimize=True)


if __name__ == "__main__":
    main()
