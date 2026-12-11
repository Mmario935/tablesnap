<#
.SYNOPSIS
    Remove TableSnap for the current user on Windows: app files, Start menu entries and the PATH entry.
    MSYS2 and its packages are kept. Add -Purge to also delete the cache (log and last capture).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File uninstall.ps1
    powershell -ExecutionPolicy Bypass -File uninstall.ps1 -Purge
#>
param([switch]$Purge)
$ErrorActionPreference = 'Stop'

$App = Join-Path $env:LOCALAPPDATA 'TableSnap'
if (Test-Path $App) { Remove-Item -Recurse -Force $App }
$Programs = [Environment]::GetFolderPath('Programs')
foreach ($name in 'TableSnap', 'TableSnap (from last screenshot)') {
    $lnk = Join-Path $Programs "$name.lnk"
    if (Test-Path $lnk) { Remove-Item -Force $lnk }
}
$UserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($UserPath) {
    $kept = ($UserPath -split ';') | Where-Object { $_ -and $_ -ne $App }
    [Environment]::SetEnvironmentVariable('Path', ($kept -join ';'), 'User')
}
if ($Purge) {
    $cache = Join-Path $env:USERPROFILE '.cache\tablesnap'
    if (Test-Path $cache) { Remove-Item -Recurse -Force $cache }
}
Write-Host 'TableSnap uninstalled'
