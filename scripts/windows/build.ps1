# Build the Windows agent folder with PyInstaller. Run from the repo root in a
# normal (non-admin) PowerShell.
$ErrorActionPreference = "Stop"
Push-Location apps\desktop
if (-not (Test-Path .venv)) { py -3.13 -m venv .venv }
.venv\Scripts\pip install -e ".[windows,packaging]"
.venv\Scripts\python -m pytest -q
.venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm --distpath dist --workpath build
Pop-Location
Write-Host "Built apps\desktop\dist\jarvis-desktop\jarvis-desktop.exe"
