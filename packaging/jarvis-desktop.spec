# PyInstaller spec for the JARVIS desktop agent (build on Windows only).
#   cd apps\desktop
#   .venv\Scripts\pip install -e ".[windows,packaging]"
#   .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm
# Output folder apps\desktop\dist\jarvis-desktop\ with two programs sharing
# the same libraries:
#   JARVIS.exe          the window most people use (no console)
#   jarvis-desktop.exe  the command line (serve, pair, stop, ...)
# One-folder builds start faster and are flagged by antivirus less often than
# one-file builds. No secrets are bundled: the Gemini key lives in Windows
# Credential Manager, the session token is created at runtime.
# ruff: noqa
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

hidden = (
    collect_submodules("uvicorn")
    + collect_submodules("websockets")
    + collect_submodules("google.genai")
    + ["keyring.backends.Windows"]
)
# keyring finds its Windows backend through package entry points, and some
# libraries read their own version from metadata: ship that metadata.
datas = copy_metadata("keyring") + copy_metadata("google-genai")
common = dict(
    pathex=["../apps/desktop/src"],
    hiddenimports=hidden,
    datas=datas,
    excludes=["pytest", "mypy", "ruff"],
)

cli = Analysis(["../apps/desktop/src/jarvis_desktop/main.py"], **common)
gui = Analysis(["../apps/desktop/src/jarvis_desktop/gui.py"], **common)

cli_exe = EXE(
    PYZ(cli.pure),
    cli.scripts,
    [],
    exclude_binaries=True,
    name="jarvis-desktop",
    console=True,
    uac_admin=False,  # never request elevation
)
gui_exe = EXE(
    PYZ(gui.pure),
    gui.scripts,
    [],
    exclude_binaries=True,
    name="JARVIS",
    console=False,
    uac_admin=False,
)
coll = COLLECT(
    cli_exe,
    cli.binaries,
    cli.datas,
    gui_exe,
    gui.binaries,
    gui.datas,
    name="jarvis-desktop",
)
