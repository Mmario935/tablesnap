<#
.SYNOPSIS
    Install TableSnap for the current user on Windows 10/11.

.DESCRIPTION
    TableSnap runs on the GTK 4, Python and Tesseract packages of MSYS2 (https://www.msys2.org).
    The installer installs MSYS2 with winget if it is missing, adds the packages TableSnap needs (only the missing
    ones), copies the app to %LOCALAPPDATA%\TableSnap and adds TableSnap to the Start menu.
    The cloned folder can be deleted afterwards.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install.ps1
    powershell -ExecutionPolicy Bypass -File install.ps1 -Shortcut "Ctrl+Alt+T"
    powershell -ExecutionPolicy Bypass -File install.ps1 -Shortcut "Ctrl+Alt+T" -Clipboard
    powershell -ExecutionPolicy Bypass -File install.ps1 -NoDeps
#>
param(
    [string]$Shortcut = '',   # keyboard shortcut for the Start menu entry, e.g. "Ctrl+Alt+T"
    [switch]$Clipboard,       # the shortcut reads the last screenshot (Win+Shift+S) instead of opening the snip tool
    [switch]$NoDeps           # do not install MSYS2 or packages
)
$ErrorActionPreference = 'Stop'

$Src = $PSScriptRoot
$Version = [regex]::Match((Get-Content -Raw (Join-Path $Src 'tablesnap\__init__.py')), "__version__ = '([^']+)'").Groups[1].Value
$Msys = if ($env:TABLESNAP_MSYS2) { $env:TABLESNAP_MSYS2 } else { 'C:\msys64' }
$Bash = Join-Path $Msys 'usr\bin\bash.exe'
$Bin = Join-Path $Msys 'ucrt64\bin'
$Py = Join-Path $Bin 'python.exe'
$PyW = Join-Path $Bin 'pythonw.exe'
$Packages = @('python', 'gtk4', 'python-gobject', 'python-pillow', 'python-numpy', 'adwaita-icon-theme',
              'tesseract-ocr', 'tesseract-data-eng', 'tesseract-data-spa') | ForEach-Object { "mingw-w64-ucrt-x86_64-$_" }

# ---------------------------------------------------------------- dependencies (MSYS2)
if (-not $NoDeps) {
    if (-not (Test-Path $Bash)) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            throw "MSYS2 is required. Install it from https://www.msys2.org (in $Msys) and run this installer again."
        }
        Write-Host 'Installing MSYS2 with winget...'
        winget install --id MSYS2.MSYS2 --exact --accept-source-agreements --accept-package-agreements
        if (-not (Test-Path $Bash)) { throw "MSYS2 was not installed in $Msys." }
    }
    $env:MSYSTEM = 'UCRT64'
    $env:CHERE_INVOKING = '1'
    & $Bash -lc ('pacman -Q ' + ($Packages -join ' ') + ' >/dev/null 2>&1')
    if ($LASTEXITCODE -eq 0) {
        Write-Host 'MSYS2 packages: OK'
    } else {
        Write-Host 'Installing the MSYS2 packages TableSnap needs (the first time can take several minutes)...'
        & $Bash -lc 'pacman -Syu --noconfirm'      # may stop after updating MSYS2 itself: run it twice
        & $Bash -lc 'pacman -Syu --noconfirm'
        & $Bash -lc ('pacman -S --needed --noconfirm ' + ($Packages -join ' '))
        if ($LASTEXITCODE -ne 0) { throw "pacman could not install the packages (exit code $LASTEXITCODE)." }
    }
}
if (-not (Test-Path $Py)) { throw "No Python in $Bin. Run the installer without -NoDeps." }
& $Py -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk; import PIL, numpy"
if ($LASTEXITCODE -ne 0) { Write-Warning 'MSYS2 Python cannot load GTK 4, Pillow or numpy: TableSnap will not start.' }

# ---------------------------------------------------------------- app files
$App = Join-Path $env:LOCALAPPDATA 'TableSnap'
New-Item -ItemType Directory -Force -Path $App | Out-Null
foreach ($d in 'tablesnap', 'icons') {
    $p = Join-Path $App $d
    if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}
Copy-Item -Recurse (Join-Path $Src 'tablesnap') $App
New-Item -ItemType Directory -Force -Path (Join-Path $App 'icons') | Out-Null
Copy-Item -Recurse (Join-Path $Src 'data\icons\hicolor') (Join-Path $App 'icons')
Copy-Item -Force (Join-Path $Src 'data\icons\tablesnap.ico') $App
Get-ChildItem -Path $App -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

$Launcher = Join-Path $App 'run_tablesnap.pyw'
Set-Content -Encoding ASCII -Path $Launcher -Value @(
    'import os, sys',
    'sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))',
    'from tablesnap.__main__ import main',
    'sys.exit(main())')
# "tablesnap" command for terminals (uses python.exe so --print and --update can write to the console)
Set-Content -Encoding ASCII -Path (Join-Path $App 'tablesnap.cmd') -Value "@`"$Py`" `"%~dp0run_tablesnap.pyw`" %*"
$UserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $UserPath) { $UserPath = '' }
if (($UserPath -split ';') -notcontains $App) {
    [Environment]::SetEnvironmentVariable('Path', (($UserPath.TrimEnd(';') + ';' + $App).TrimStart(';')), 'User')
}

# ---------------------------------------------------------------- Start menu
$Programs = [Environment]::GetFolderPath('Programs')
$Shell = New-Object -ComObject WScript.Shell
function New-TableSnapShortcut([string]$Name, [string]$Arguments, [string]$Description, [string]$HotKey) {
    $path = Join-Path $Programs "$Name.lnk"
    $keep = ''
    if (Test-Path $path) { $keep = $Shell.CreateShortcut($path).Hotkey }   # an update keeps your shortcut
    $lnk = $Shell.CreateShortcut($path)
    $lnk.TargetPath = $PyW
    $lnk.Arguments = ('"' + $Launcher + '" ' + $Arguments).Trim()
    $lnk.WorkingDirectory = $App
    $lnk.IconLocation = (Join-Path $App 'tablesnap.ico') + ',0'
    $lnk.Description = $Description
    if ($HotKey) { $lnk.Hotkey = $HotKey } elseif ($keep) { $lnk.Hotkey = $keep }
    $lnk.Save()
}
$MainKey = if ($Shortcut -and -not $Clipboard) { $Shortcut } else { '' }
$ClipKey = if ($Shortcut -and $Clipboard) { $Shortcut } else { '' }
New-TableSnapShortcut 'TableSnap' '' 'Screenshot a table and copy it as rows and columns' $MainKey
New-TableSnapShortcut 'TableSnap (from last screenshot)' '--clipboard' 'Read the table from your last screenshot' $ClipKey

Write-Host "Installed TableSnap $Version in $App and the Start menu."
if ($Shortcut) { Write-Host "Shortcut $Shortcut -> TableSnap" }
Write-Host 'Open a new terminal to use the "tablesnap" command.'
