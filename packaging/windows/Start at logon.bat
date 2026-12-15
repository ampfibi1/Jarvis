@echo off
rem Start JARVIS automatically when you sign in (not as admin). Run "Start at logon.bat remove" to undo.
cd /d "%~dp0"
if /i "%~1"=="remove" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-startup.ps1" -Remove
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-startup.ps1" -Exe "%~dp0jarvis-desktop.exe"
)
pause
