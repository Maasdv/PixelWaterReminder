<#
.SYNOPSIS
    One-command build: tests -> icon/images -> PyInstaller -> Inno Setup installer.

.EXAMPLE
    .\build.ps1                          # everything, icon from assets\icon.json
.EXAMPLE
    .\build.ps1 -Icon C:\art\drop.png    # build with another icon (.json sprite, image or .ico)
.EXAMPLE
    .\build.ps1 -SkipInstaller           # just the app folder in dist\PixelWaterReminder
.EXAMPLE
    .\build.ps1 -SkipTests -Python py    # use another Python launcher/interpreter

.NOTES
    Needs Python 3.10+ (3.14 is what 1.0 shipped with) and, for the installer,
    Inno Setup 6.5 or newer. Output: dist\PixelWaterReminder_Setup.exe
#>
[CmdletBinding()]
param(
    [string]$Icon,
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [string]$Python = "py -3.14"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Step([string]$Title, [scriptblock]$Command) {
    Write-Host "`n==> $Title" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "'$Title' failed with exit code $LASTEXITCODE" }
}

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    $parts = @($Python -split " " | Where-Object { $_ })
    $launcher = $parts[0]
    $launcherArgs = @($parts | Select-Object -Skip 1)
    Invoke-Step "Create virtual environment" { & $launcher @launcherArgs -m venv .venv }
}
Invoke-Step "Install build dependencies" { & $venvPython -m pip install --quiet --upgrade pip; & $venvPython -m pip install --quiet -e ".[dev]" }

if (-not $SkipTests) {
    Invoke-Step "Run tests" { & $venvPython -m pytest -q }
}

$assetArgs = @("--preview")
if ($Icon) { $assetArgs += @("--icon", (Resolve-Path $Icon).Path) }
Invoke-Step "Generate icon and installer images" { & $venvPython tools\make_assets.py @assetArgs }

Invoke-Step "Build app with PyInstaller" {
    & $venvPython -m PyInstaller packaging\PixelWaterReminder.spec --noconfirm --clean --distpath dist --workpath build\pyinstaller
}

if ($SkipInstaller) {
    Write-Host "`nApp folder: dist\PixelWaterReminder" -ForegroundColor Green
    return
}

$iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    $iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) { throw "Inno Setup (ISCC.exe) not found. Install Inno Setup 6.5+ or use -SkipInstaller." }

$version = (& $venvPython -c "import pixel_water_reminder as p; print(p.__version__)").Trim()
Invoke-Step "Build installer $version" { & $iscc "/DAppVersion=$version" packaging\installer.iss }
Write-Host "`nInstaller: dist\PixelWaterReminder_Setup.exe" -ForegroundColor Green
