#requires -Version 5.1
<#
.SYNOPSIS
  Runs only the local API with auto-reload (http://127.0.0.1:8787).

.DESCRIPTION
  Useful when the UI is already running in another terminal or when the
  built UI should be served by FastAPI. Press Ctrl+C to stop.
#>
[CmdletBinding()]
param(
    [int]$Port = 8787,
    [switch]$MockObs
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Python environment is missing. Run .\scripts\setup.ps1 first."
}

if ($MockObs) {
    $env:BGS_OBS__MODE = "mock"
    Write-Host "OBS mode: mock (no OBS Studio required)" -ForegroundColor Yellow
}

Set-Location (Join-Path $Root "services\local-api")
Write-Host "Local API: http://127.0.0.1:$Port  (docs: /docs)" -ForegroundColor Green
& $venvPython -m uvicorn app.main:app --host 127.0.0.1 --port $Port --reload
