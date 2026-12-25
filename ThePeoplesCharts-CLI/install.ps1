# Install The People's Charts CLI on Windows: adds the "peopleschart" command for your user.
#   install.cmd              install or update
#   install.cmd -Uninstall   remove
param([switch]$Uninstall)
$ErrorActionPreference = "Stop"

$appDir = Join-Path $env:LOCALAPPDATA "Programs\peopleschart"
$app = Join-Path $appDir "peopleschart.pyz"
$command = Join-Path $appDir "peopleschart.cmd"

function Set-UserPath([bool]$present) {
    # Edit the registry value directly so entries like %USERPROFILE% are not expanded.
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey("Environment", $true)
    $old = [string]$key.GetValue("Path", "", "DoNotExpandEnvironmentNames")
    $parts = @($old -split ";" | Where-Object { $_ -and $_ -ne $appDir })
    if ($present) { $parts += $appDir }
    $key.SetValue("Path", ($parts -join ";"), "ExpandString")
    $key.Close()
    # Setting any variable tells Windows that the environment changed.
    [Environment]::SetEnvironmentVariable("PEOPLESCHART_REFRESH", "1", "User")
    [Environment]::SetEnvironmentVariable("PEOPLESCHART_REFRESH", $null, "User")
}

if ($Uninstall) {
    Remove-Item $app, $command -ErrorAction SilentlyContinue
    if ((Test-Path $appDir) -and -not (Get-ChildItem $appDir)) { Remove-Item $appDir }
    Set-UserPath $false
    Write-Host "Removed the peopleschart command. Your decisions.json files were kept."
    exit 0
}

$python = $null
foreach ($candidate in @(@("py", "-3"), @("python"))) {
    try {
        $rest = @($candidate | Select-Object -Skip 1)
        $found = & $candidate[0] @rest -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $found) { $python = $found; break }
    } catch { }
}
if (-not $python) {
    Write-Host "Python 3.10 or newer was not found."
    Write-Host "Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
    exit 1
}

New-Item -ItemType Directory -Force $appDir | Out-Null
& $python (Join-Path $PSScriptRoot "build.py") $app
if ($LASTEXITCODE -ne 0) { exit 1 }
# chcp 65001 lets the command file hold a Python path with non-English characters.
$shim = "@echo off`r`nsetlocal`r`nchcp 65001 >nul`r`n`"$python`" `"%~dp0peopleschart.pyz`" %*`r`n"
[IO.File]::WriteAllText($command, $shim, (New-Object Text.UTF8Encoding $false))
Set-UserPath $true
Write-Host "Installed: $command"
Write-Host "Open a new terminal, then type: peopleschart"
