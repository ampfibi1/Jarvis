# Installs the newest JARVIS for the current user, without administrator rights:
#
#   irm https://raw.githubusercontent.com/ampfibi1/Jarvis/main/scripts/windows/install.ps1 | iex
#
# It downloads JARVIS-Setup.exe from this project's GitHub releases, compares it with
# the checksum published there, and only then runs it.

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'  # the bar makes Windows PowerShell very slow
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    if (-not [Environment]::Is64BitOperatingSystem) { throw 'JARVIS needs a 64-bit Windows 10 or 11.' }

    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if ($me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $env:JARVIS_INSTALL_DRY_RUN) {
        throw 'This window runs as administrator. JARVIS does not need that. Open PowerShell normally from the Start menu and paste the line again. If you see this again, this Windows account runs everything as administrator: use a normal account.'
    }

    $name = 'JARVIS-Setup.exe'
    $from = if ($env:JARVIS_INSTALL_FROM) { $env:JARVIS_INSTALL_FROM } else { 'https://github.com/ampfibi1/Jarvis/releases/latest/download' }
    $folder = Join-Path ([IO.Path]::GetTempPath()) ('jarvis-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $folder | Out-Null
    try {
        Write-Host 'Downloading JARVIS...'
        $setup = Join-Path $folder $name
        $sums = Join-Path $folder 'SHA256SUMS.txt'
        Invoke-WebRequest "$from/SHA256SUMS.txt" -OutFile $sums -UseBasicParsing
        Invoke-WebRequest "$from/$name" -OutFile $setup -UseBasicParsing

        $line = @(Get-Content $sums | Where-Object { $_ -match ('^[0-9a-fA-F]{64} [ *]' + [regex]::Escape($name) + '$') })
        if ($line.Count -ne 1) { throw "No checksum for $name. Nothing was installed." }
        $sha = [Security.Cryptography.SHA256]::Create()
        $stream = [IO.File]::OpenRead($setup)
        try { $actual = -join ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString('x2') }) }
        finally { $stream.Dispose(); $sha.Dispose() }
        if ($actual -ne $line[0].Substring(0, 64)) {
            throw 'The download does not match its checksum. Nothing was installed.'
        }

        Write-Host 'Installing...'
        if ($env:JARVIS_INSTALL_DRY_RUN) { Write-Host 'Checksum is right (dry run, nothing installed).'; return }
        # Not -Wait: that also waits for JARVIS, which the installer opens at the end.
        $p = Start-Process $setup -ArgumentList '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru
        $null = $p.Handle  # keeps the exit code readable
        $p.WaitForExit()
        if ($p.ExitCode -ne 0) { throw "The installer stopped with code $($p.ExitCode)." }
        Write-Host 'Done. JARVIS is open: follow the two steps in its window.'
    }
    finally {
        Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue
    }
}
