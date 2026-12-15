# Build JARVIS-Setup.exe locally (CI does the same in .github/workflows/build.yml).
# Needs Python 3.13 and Inno Setup 6. Run from the repo root in a normal
# (non-admin) PowerShell.
$ErrorActionPreference = "Stop"
Push-Location apps\desktop
try {
    if (-not (Test-Path .venv)) { py -3.13 -m venv .venv }
    .venv\Scripts\pip install -e ".[windows,packaging,dev]"
    .venv\Scripts\python -m pytest -q
    .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm --distpath dist --workpath build
} finally {
    Pop-Location
}
$ver = (Select-String -Path apps\desktop\src\jarvis_desktop\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$ver" packaging\windows\jarvis.iss
Write-Host "Built apps\desktop\dist\JARVIS-Setup.exe"
