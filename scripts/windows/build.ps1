# Build JARVIS-Windows.zip locally (CI does the same in .github/workflows/build.yml).
# Run from the repo root in a normal (non-admin) PowerShell.
$ErrorActionPreference = "Stop"
Push-Location apps\desktop
try {
    if (-not (Test-Path .venv)) { py -3.13 -m venv .venv }
    .venv\Scripts\pip install -e ".[windows,packaging,dev]"
    .venv\Scripts\python -m pytest -q
    .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm --distpath dist --workpath build
    $out = "dist\jarvis-desktop"
    Copy-Item ..\..\packaging\windows\*.bat $out
    Copy-Item ..\..\scripts\windows\install-startup.ps1 $out
    Copy-Item ..\..\docs\INSTALL.md $out
    Compress-Archive -Path "$out\*" -DestinationPath dist\JARVIS-Windows.zip -Force
} finally {
    Pop-Location
}
Write-Host "Built apps\desktop\dist\JARVIS-Windows.zip"
