# PyInstaller spec for the JARVIS desktop agent (build on Windows only).
#   cd apps\desktop
#   .venv\Scripts\pip install -e ".[windows,packaging]"
#   .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm
# Output: apps\desktop\dist\jarvis-desktop\jarvis-desktop.exe (one-folder build;
# one-folder starts faster and is less often flagged by antivirus than one-file).
# No secrets are bundled: the Gemini key lives in Windows Credential Manager or
# the environment, the session token is created at runtime.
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

a = Analysis(
    ["../apps/desktop/src/jarvis_desktop/main.py"],
    pathex=["../apps/desktop/src"],
    hiddenimports=hidden,
    datas=datas,
    excludes=["tkinter", "pytest", "mypy", "ruff"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="jarvis-desktop",
    console=True,  # the console window is the visible "agent is running" indicator
    uac_admin=False,  # never request elevation
)
coll = COLLECT(exe, a.binaries, a.datas, name="jarvis-desktop")
