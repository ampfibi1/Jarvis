"""Pack the built program for the Microsoft Store: JARVIS.msix.

    python packaging/windows/store/make_msix.py

Needs apps/desktop/dist/jarvis-desktop (see packaging/jarvis-desktop.spec) and the Windows
SDK. The Store signs the package itself, so nobody gets a warning. Until then it can only
be installed on a PC that trusts a test signature; the build on GitHub does that to try it.

Three values come from the app's page in Partner Center ("Product identity"); they are
public. Without them the package gets a name for tests, which the Store refuses.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from string import Template
from xml.sax.saxutils import escape

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DIST = ROOT / "apps" / "desktop" / "dist"
sys.path.insert(0, str(ROOT / "scripts"))
from make_icon import draw  # noqa: E402


def version() -> str:
    text = (ROOT / "apps/desktop/src/jarvis_desktop/__init__.py").read_text(encoding="utf8")
    found = re.search(r'__version__ = "(\d+)\.(\d+)\.(\d+)"', text)
    if not found:
        raise SystemExit("could not read __version__")
    # The Store keeps the last number for itself, and refuses versions that begin with 0.
    major, minor, patch = map(int, found.groups())
    return f"{major + 1}.{minor}.{patch}.0"


def manifest(env: dict[str, str]) -> str:
    values = {
        "identity": env.get("STORE_IDENTITY") or "JARVIS.Test",
        "publisher": env.get("STORE_PUBLISHER") or "CN=JARVIS Test",
        "publisher_name": env.get("STORE_PUBLISHER_NAME") or "JARVIS (test)",
        "name": env.get("STORE_NAME") or "JARVIS",
        "version": version(),
    }
    text = (HERE / "AppxManifest.xml").read_text(encoding="utf8")
    return Template(text).substitute({k: escape(v, {'"': "&quot;"}) for k, v in values.items()})


def pictures(folder: Path) -> None:
    folder.mkdir()
    draw(50).save(folder / "StoreLogo.png")
    for scale in (100, 200):
        for name, size in (("Square150x150Logo", 150), ("Square44x44Logo", 44)):
            draw(size * scale // 100).save(folder / f"{name}.scale-{scale}.png")
        wide = Image.new("RGBA", (310 * scale // 100, 150 * scale // 100), (0, 0, 0, 0))
        logo = draw(150 * scale // 100)
        wide.paste(logo, ((wide.width - logo.width) // 2, 0))
        wide.save(folder / f"Wide310x150Logo.scale-{scale}.png")
    # The taskbar and the Start menu: the logo alone, without a coloured square.
    for size in (16, 24, 32, 48, 256):
        for form in ("", "_altform-unplated", "_altform-lightunplated"):
            draw(size, part=0.72 if size > 48 else 0.86).save(
                folder / f"Square44x44Logo.targetsize-{size}{form}.png"
            )


def sdk(tool: str) -> str:
    kits = Path(os.environ["PROGRAMFILES(X86)"]) / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob(f"10.*/x64/{tool}"), key=lambda p: [*map(int, p.parts[-3].split("."))])
    if not found:
        raise SystemExit(f"{tool} is missing: install the Windows SDK")
    return str(found[-1])


def run(*command: str | Path, cwd: Path) -> None:
    done = subprocess.run(  # noqa: S603
        [str(c) for c in command], cwd=cwd, capture_output=True, text=True, errors="replace"
    )
    if done.returncode:  # it lists every file before it says what is wrong
        said = (done.stdout + done.stderr).splitlines()
        raise SystemExit("\n".join([*said[-25:], f"{Path(command[0]).name} failed"]))


def main() -> None:
    program, layout, out = DIST / "jarvis-desktop", DIST / "msix", DIST / "JARVIS.msix"
    if not (program / "JARVIS.exe").is_file():
        raise SystemExit("build the program first (packaging/jarvis-desktop.spec)")
    shutil.rmtree(layout, ignore_errors=True)
    shutil.copytree(program, layout)
    pictures(layout / "Assets")
    (layout / "AppxManifest.xml").write_text(manifest(dict(os.environ)), encoding="utf8")
    # resources.pri: which picture is for which size and background
    config = DIST / "priconfig.xml"
    run(sdk("makepri.exe"), "createconfig", "/cf", config, "/dq", "en-US", "/o", cwd=layout)
    # One package for every screen, not one more for each size.
    config.write_text(
        re.sub(r"<packaging>.*?</packaging>", "", config.read_text("utf8"), flags=re.S), "utf8"
    )
    run(
        *(sdk("makepri.exe"), "new", "/pr", layout, "/cf", config),
        *("/mn", layout / "AppxManifest.xml", "/of", layout / "resources.pri", "/o"),
        cwd=layout,
    )
    run(sdk("makeappx.exe"), "pack", "/d", layout, "/p", out, "/o", cwd=DIST)
    print("wrote", out)


if __name__ == "__main__":
    main()
