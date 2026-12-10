#requires -Version 5.1
<#
.SYNOPSIS
  One-time developer setup for Battlegrounds Studio on Windows.

.DESCRIPTION
  Creates the Python virtual environment, installs the local API and the
  desktop UI dependencies, and verifies the required toolchain. Safe to
  re-run: existing environments are reused.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Require-Command([string]$Name, [string]$Hint) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $command) {
        throw "Missing '$Name'. $Hint"
    }
    return $command.Source
}

Write-Host "Battlegrounds Studio setup" -ForegroundColor Yellow
Write-Host "Repository: $Root"

Write-Step "Checking required tools"
$python = Require-Command "python" "Install Python 3.12 or newer from https://www.python.org/downloads/windows/ and enable 'Add python.exe to PATH'."
& $python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.12 or newer is required."
}
$node = Require-Command "node" "Install Node.js 20 LTS from https://nodejs.org/."
$pnpm = Require-Command "pnpm" "Install pnpm with: corepack enable  (or: npm install -g pnpm@9)."
$ffmpeg = Get-Command "ffmpeg" -ErrorAction SilentlyContinue
if (-not $ffmpeg) {
    Write-Warning "FFmpeg was not found on PATH. Recording analysis and rendering need it: winget install Gyan.FFmpeg"
}

Write-Host ("python : {0}" -f (& $python --version))
Write-Host ("node   : {0}" -f (& $node --version))
Write-Host ("pnpm   : {0}" -f (& $pnpm --version))

Write-Step "Creating Python virtual environment (.venv)"
if (-not (Test-Path (Join-Path $Root ".venv\Scripts\python.exe"))) {
    & $python -m venv (Join-Path $Root ".venv")
}
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"

Write-Step "Installing the local API (editable, with dev tools)"
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -e (Join-Path $Root "services\local-api[dev]")
if ($LASTEXITCODE -ne 0) { throw "Python dependency installation failed." }

Write-Step "Installing desktop UI dependencies"
& $pnpm --dir (Join-Path $Root "apps\desktop") install
if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }

Write-Step "Done"
Write-Host "Start the app with: .\scripts\dev-start.ps1" -ForegroundColor Green
Write-Host "Diagnostics:        .\scripts\check-env.ps1"
