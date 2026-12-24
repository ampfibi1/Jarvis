"""Copy the water's shader from the PC program into the app.

    python scripts/sync_water.py

The phone app and the browser draw the same water as the bar on the PC. Change only
apps/desktop/src/jarvis_desktop/assets/water.glsl, then run this. A test in the app fails
when the two differ.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "apps/desktop/src/jarvis_desktop/assets/water.glsl"
COPY = ROOT / "apps/mobile/src/ui/water/shader.ts"

if __name__ == "__main__":
    text = SOURCE.read_text(encoding="utf-8")
    if "`" in text or "${" in text:
        raise SystemExit("the shader must not contain ` or ${")
    note = "// Made by scripts/sync_water.py from water.glsl; do not edit."
    code = f"{note}\nexport const SHADER = `{text}`;\n"
    COPY.write_text(code, encoding="utf-8", newline="\n")
