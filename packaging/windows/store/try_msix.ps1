# Installs JARVIS.msix on this PC with a signature made for this run, and tries it.
# For the build on GitHub: it trusts that signature for the whole PC and needs an administrator.
$ErrorActionPreference = 'Stop'
if (-not $env:GITHUB_ACTIONS) { throw 'Only for the build on GitHub.' }
$root = Resolve-Path "$PSScriptRoot\..\..\.."
$msix = "$root\apps\desktop\dist\JARVIS-try.msix"
Copy-Item "$root\apps\desktop\dist\JARVIS.msix" $msix  # the one for the Store stays unsigned

[xml]$manifest = Get-Content "$root\apps\desktop\dist\msix\AppxManifest.xml"
$cert = New-SelfSignedCertificate -Type Custom -Subject $manifest.Package.Identity.Publisher `
    -KeyUsage DigitalSignature -FriendlyName 'JARVIS try' -CertStoreLocation Cert:\CurrentUser\My `
    -TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.3', '2.5.29.19={text}')
Export-Certificate -Cert $cert -FilePath "$env:RUNNER_TEMP\try.cer" | Out-Null
Import-Certificate -FilePath "$env:RUNNER_TEMP\try.cer" -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
$signtool = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\signtool.exe" | Select-Object -Last 1).FullName
& $signtool sign /fd SHA256 /sha1 $cert.Thumbprint $msix
if ($LASTEXITCODE -ne 0) { throw 'signing failed' }

Add-AppxPackage $msix
$app = Get-AppxPackage $manifest.Package.Identity.Name
if (-not $app) { throw 'not installed' }
$cli = "$env:LOCALAPPDATA\Microsoft\WindowsApps\jarvis-desktop.exe"

# Every Windows feature works from inside the package, and the program knows where it is.
$doctor = & $cli doctor
$doctor
if ($LASTEXITCODE -ne 0) { throw 'a Windows feature is missing in the package' }
if (-not ($doctor -match 'Microsoft Store')) { throw 'JARVIS does not notice that it is a Store app' }

# The program works inside the package. With a pretend desktop: JARVIS refuses to control a
# real one as administrator, which everything on this PC is.
Start-Process $cli -ArgumentList 'serve', '--fake' -NoNewWindow
$ok = $false
for ($i = 0; $i -lt 40 -and -not $ok; $i++) { Start-Sleep 1; & $cli status | Out-Null; $ok = $LASTEXITCODE -eq 0 }
if (-not $ok) { throw 'the program did not start' }
Get-Process jarvis-desktop | Stop-Process -Force

# The entry in the Start menu opens the window (here it only says the line about administrators).
Start-Process explorer.exe "shell:AppsFolder\$($app.PackageFamilyName)!JARVIS"
$window = $null
for ($i = 0; $i -lt 40 -and -not $window; $i++) { Start-Sleep 1; $window = Get-Process JARVIS -ErrorAction SilentlyContinue | Where-Object MainWindowHandle }
if (-not $window) { throw 'JARVIS.exe does not open from the Start menu' }

# Programs that JARVIS opens use the person's own folders.
$name = 'jarvis-try-' + [guid]::NewGuid().ToString('N')
$python = (Get-Command python).Source
Invoke-CommandInDesktopPackage -PackageFamilyName $app.PackageFamilyName -AppId JARVIS `
    -Command $python -Args "`"$PSScriptRoot\try_outside.py`" $name `"$env:RUNNER_TEMP`""
$real = "$env:LOCALAPPDATA\$name.txt"
for ($i = 0; $i -lt 20 -and -not (Test-Path $real); $i++) { Start-Sleep 1 }
Get-Content "$env:RUNNER_TEMP\$name.log" -ErrorAction SilentlyContinue
if (-not (Test-Path $real)) { throw 'a program started by JARVIS got the folders of the package' }

Get-Process JARVIS | Stop-Process -Force
Remove-AppxPackage $app.PackageFullName
Write-Host 'The Store package installs, opens and works.'
