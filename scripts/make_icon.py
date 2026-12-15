"""Draw the JARVIS icon (run once; the outputs are committed).

    python scripts/make_icon.py

Writes packaging/windows/jarvis.ico (installer and exe icon),
apps/desktop/src/jarvis_desktop/assets/jarvis.png (window icon) and
apps/mobile/assets/icon.png and adaptive-icon.png (phone app icon, 1024 px).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TOP = (37, 99, 235)  # blue-600
BOTTOM = (79, 70, 229)  # indigo-600


def draw(
    size: int, rounded: bool = True, background: bool = True, scale: float = 1.0
) -> Image.Image:
    s = size * 4  # draw large, then downscale for smooth edges
    grad = Image.new("RGB", (s, s))
    px = grad.load()
    for y in range(s):
        t = y / (s - 1)
        c = tuple(int(TOP[i] + (BOTTOM[i] - TOP[i]) * t) for i in range(3))
        for x in range(s):
            px[x, y] = c
    mask = Image.new("L", (s, s), 0)
    md = ImageDraw.Draw(mask)
    if rounded:
        md.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=255)
    else:
        md.rectangle((0, 0, s - 1, s - 1), fill=255)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    if background:
        img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    c = s / 2
    # Outer ring with a gap at the top-right, like a "listening" indicator.
    r = s * 0.30 * scale
    w = int(s * 0.075 * scale)
    d.arc((c - r, c - r, c + r, c + r), start=-20, end=290, fill="white", width=w)
    # Centre dot.
    r2 = s * 0.11 * scale
    d.ellipse((c - r2, c - r2, c + r2, c + r2), fill="white")
    # Small dot in the ring's gap.
    import math

    a = math.radians(-55)
    dx, dy = c + r * math.cos(a), c + r * math.sin(a)
    r3 = s * 0.045 * scale
    d.ellipse((dx - r3, dy - r3, dx + r3, dy + r3), fill=(191, 219, 254))
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    ico = ROOT / "packaging" / "windows" / "jarvis.ico"
    big = draw(256)
    big.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    draw(64).save(ROOT / "apps" / "desktop" / "src" / "jarvis_desktop" / "assets" / "jarvis.png")
    mobile = ROOT / "apps" / "mobile" / "assets"
    mobile.mkdir(exist_ok=True)
    if mobile.is_dir():
        draw(1024, rounded=False).save(mobile / "icon.png")
        # Android adaptive icon: ring only, inside the 66% safe zone.
        draw(1024, background=False, scale=0.7).save(mobile / "adaptive-icon.png")
    print("wrote", ico)


if __name__ == "__main__":
    main()
