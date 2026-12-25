# Build JARVIS-Setup.exe locally (CI does the same in .github/workflows/build.yml).
# Needs Python 3.13 and Inno Setup 6. Run from the repo root in a normal
# (non-admin) PowerShell.
$ErrorActionPreference = "Stop"
# PowerShell goes on after a program that failed, here with an installer nobody should get.
function Assert-Done([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What failed." } }
Push-Location apps\desktop
try {
    if (-not (Test-Path .venv)) { py -3.13 -m venv .venv; Assert-Done "Making .venv" }
    .venv\Scripts\pip install -e ".[windows,packaging,dev]"
    Assert-Done "Installing the packages"
    .venv\Scripts\python -m pytest -q
    Assert-Done "Testing"
    .venv\Scripts\pyinstaller ..\..\packaging\jarvis-desktop.spec --noconfirm --distpath dist --workpath build
    Assert-Done "Building the program"
} finally {
    Pop-Location
}
$ver = (Select-String -Path apps\desktop\src\jarvis_desktop\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$ver" packaging\windows\jarvis.iss
Assert-Done "Building the installer"
Write-Host "Built apps\desktop\dist\JARVIS-Setup.exe"
