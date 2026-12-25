"""Record the water ball for PCs whose graphics driver cannot draw it.

    apps/desktop/.venv/Scripts/python scripts/record_water.py

Needs Windows and a graphics chip that draws it right. Run it after a change of water.glsl.
Each look becomes one sheet of small pictures in assets/, the last ones fading into the
first, so that it goes round without a jump. island_art.py plays them.
"""

from __future__ import annotations

from PIL import Image

from jarvis_desktop.island import LOOKS, SIDE
from jarvis_desktop.island_art import ACROSS, COLUMNS, PACE, PICTURES, RECORDED, Scene, draw
from jarvis_desktop.water_gl import ASSETS, Painter

FADE = 10


def main() -> None:
    painter = Painter()
    scale = ACROSS / SIDE
    for mode in RECORDED:
        look = LOOKS[mode]

        def shot(n: int) -> Image.Image:
            t = n / PACE
            middle = (SIDE / 2, SIDE / 2)
            return draw(painter, Scene(scale, middle, SIDE * 0.38, look, 3 + 0.9 * t, 5 + t))  # noqa: B023

        sheet = Image.new("RGBa", (COLUMNS * ACROSS, PICTURES // COLUMNS * ACROSS))
        for n in range(PICTURES):
            picture = shot(n)
            if n >= PICTURES - FADE:
                by = (n - (PICTURES - FADE) + 1) / (FADE + 1)
                picture = Image.blend(picture, shot(n - PICTURES), by)
            sheet.paste(picture, (n % COLUMNS * ACROSS, n // COLUMNS * ACROSS))
        path = ASSETS / f"water_{mode}.webp"
        sheet.convert("RGBA").save(path, quality=82, method=6)
        print(path.name, path.stat().st_size // 1000, "kB")


if __name__ == "__main__":
    main()
