# PyInstaller spec for the JARVIS desktop agent. Builds for the system it runs on.
#   cd apps\desktop
#   .venv\Scripts\pip install -e ".[windows,packaging]"        (Linux: [linux,packaging], Mac: [mac,packaging])
#   .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm
# Output folder apps\desktop\dist\jarvis-desktop\ with two programs sharing
# the same libraries:
#   JARVIS.exe          the window most people use (no console)
#   jarvis-desktop.exe  the command line (serve, pair, stop, ...)
# On Linux they have the same names without .exe. On a Mac both are in dist/JARVIS.app.
# One-folder builds start faster and are flagged by antivirus less often than
# one-file builds. No secrets are bundled: the AI keys live in the password store
# of the PC, the session token is created at runtime.
# ruff: noqa
import os
import re
import sys

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules, copy_metadata

if sys.platform == "win32":
    import comtypes.client
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    # Generates comtypes.gen.UIAutomationClient now, so the packaged app has it.
    comtypes.client.GetModule("UIAutomationCore.dll")
    system = (
        collect_submodules("comtypes.gen")
        + ["keyring.backends.Windows", "comtypes.client.dynamic", "comtypes.stream"]
    )
elif sys.platform == "darwin":
    system = ["keyring.backends.macOS", "keyring.backends.macOS.api"]
else:
    system = (
        collect_submodules("Xlib")
        + collect_submodules("jeepney")
        + collect_submodules("secretstorage")
        + ["keyring.backends.SecretService"]
    )

hidden = (
    collect_submodules("uvicorn")
    + collect_submodules("websockets")
    + collect_submodules("google.genai")
    + collect_submodules("anthropic.resources")  # loaded only when used
    + system
)
# keyring finds its backend through package entry points, and some
# libraries read their own version from metadata: ship that metadata.
datas = copy_metadata("keyring") + copy_metadata("google-genai") + copy_metadata("anthropic")
if sys.platform == "linux":  # LGPL: its licence goes with it
    datas += copy_metadata("python-xlib")
# The window icon (PNG) used by the JARVIS window at runtime.
datas += [("../apps/desktop/src/jarvis_desktop/assets", "jarvis_desktop/assets")]
datas += [
    (f"../apps/desktop/src/jarvis_desktop/orchestration/{name}.json", "jarvis_desktop/orchestration")
    for name in ("phrases", "sites", "nicknames")
]
datas += [("../LICENSE", "."), ("../THIRD_PARTY_NOTICES.md", "."), ("Apache-2.0.txt", ".")]
datas += copy_metadata("vosk") + copy_metadata("srt") + copy_metadata("tqdm") + copy_metadata("requests")
# The app for browsers. A release without it would leave iPhones and Macs out.
WEB = "../apps/desktop/src/jarvis_desktop/web"
if not os.path.isfile(os.path.join(SPECPATH, WEB, "index.html")):
    raise SystemExit("browser app missing: run 'npm ci && npm run build:web' in apps/mobile")
datas += [(WEB, "jarvis_desktop/web")]


init = os.path.join(SPECPATH, "../apps/desktop/src/jarvis_desktop/__init__.py")
with open(init, encoding="utf8") as f:
    version = re.search(r'__version__ = "([\d.]+)"', f.read())[1]


def about(file, what):
    """What Windows shows in the file's properties and in Task Manager. Programs that say
    nothing about themselves are also what virus scanners distrust first."""
    if sys.platform != "win32":
        return None
    numbers = (*map(int, version.split(".")), 0)
    texts = {
        "CompanyName": "JARVIS (open source)",
        "FileDescription": what,
        "FileVersion": version,
        "InternalName": file,
        "LegalCopyright": "MIT licence, github.com/ampfibi1/Jarvis",
        "OriginalFilename": file,
        "ProductName": "JARVIS",
        "ProductVersion": version,
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(*t) for t in texts.items()])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )


# Made by scripts/make_icon.py.
ICON = "mac/jarvis.icns" if sys.platform == "darwin" else "windows/jarvis.ico"
# The listener for short commands. Its library for Macs ends in .dyld, unlike all others.
listeners = collect_dynamic_libs("vosk", search_patterns=["*.dll", "lib*.so", "*.dyld"])
if not listeners:
    raise SystemExit("the library of Vosk is missing")
common = dict(
    binaries=listeners,
    pathex=["../apps/desktop/src"],
    hiddenimports=hidden,
    datas=datas,
    # On a Mac, the part of mss for Linux brings whatever X11 the building Mac happens to have.
    excludes=["pytest", "mypy", "ruff"] + (["mss.linux"] if sys.platform == "darwin" else []),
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
    icon=ICON,
    upx=False,  # packed programs look like hidden ones to virus scanners
    version=about("jarvis-desktop.exe", "JARVIS command line"),
    uac_admin=False,  # never request elevation
)
gui_exe = EXE(
    PYZ(gui.pure),
    gui.scripts,
    [],
    exclude_binaries=True,
    name="JARVIS",
    console=False,
    icon=ICON,
    upx=False,
    version=about("JARVIS.exe", "JARVIS"),
    uac_admin=False,
)
coll = COLLECT(
    cli_exe,
    cli.binaries,
    cli.datas,
    gui_exe,
    gui.binaries,
    gui.datas,
    upx=False,
    name="jarvis-desktop",
)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="JARVIS.app",
        icon=ICON,
        bundle_identifier="com.jarvis.desktop",
        version=version,
        info_plist={
            "CFBundleExecutable": "JARVIS",  # the window, not the command line
            "CFBundleName": "JARVIS",
            "CFBundleDisplayName": "JARVIS",
            "CFBundleVersion": version,
            "LSBackgroundOnly": False,
            "LSMinimumSystemVersion": "12.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "MIT licence, github.com/ampfibi1/Jarvis",
            "NSMicrophoneUsageDescription": (
                "JARVIS listens only after you press Talk, to do what you say."
            ),
            "NSLocalNetworkUsageDescription": (
                "Your phone reaches this Mac directly when both are on the same Wi-Fi."
            ),
        },
    )
