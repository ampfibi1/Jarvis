# Start the JARVIS agent automatically when YOU log on (not as admin, not as a
# service: desktop input only works in your interactive session).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\windows\install-startup.ps1 -Exe "C:\path\to\jarvis-desktop.exe"
#         ... -Remove   to uninstall
param(
    [string]$Exe = "",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$TaskName = "JARVIS desktop agent"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed '$TaskName'."
    exit 0
}
if (-not $Exe -or -not (Test-Path $Exe)) { throw "Pass -Exe with the full path to jarvis-desktop.exe" }
$Exe = (Resolve-Path $Exe).Path
$action = New-ScheduledTaskAction -Execute $Exe -Argument "serve"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Host "Registered '$TaskName' to run at logon (non-elevated)."
