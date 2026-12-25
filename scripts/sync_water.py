"""Copy the water of the PC program into the app.

    python scripts/sync_water.py

The phone app, the browser and the website draw the same water as the ball on the PC.
Change only apps/desktop/src/jarvis_desktop/assets/water.glsl, then run this, and
`npm run site:water` in relay/. A test fails when the two differ.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHADER = ROOT / "apps/desktop/src/jarvis_desktop/assets/water.glsl"
COPY = ROOT / "apps/mobile/src/ui/water/shader.ts"

if __name__ == "__main__":
    text = SHADER.read_text(encoding="utf-8")
    if "`" in text or "${" in text or "\\" in text:
        raise SystemExit("the shader must not contain ` or ${ or a backslash")
    note = "// Made by scripts/sync_water.py from water.glsl; do not edit."
    COPY.write_text(f"{note}\nexport const SHADER = `{text}`;\n", encoding="utf-8", newline="\n")
