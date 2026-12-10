#requires -Version 5.1
<#
.SYNOPSIS
  Starts the local API and the Vite UI for development.

.DESCRIPTION
  Launches FastAPI on http://127.0.0.1:8787 and the Vue dev server on
  http://127.0.0.1:1420, waits for both to answer, then opens the UI in the
  default browser. Logs are written to data\logs. Run .\scripts\dev-stop.ps1
  to stop both processes.

  Use -MockObs when OBS Studio is not installed; recordings then use the
  clearly-labelled mock recorder.
#>
[CmdletBinding()]
param(
    [switch]$MockObs,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
$pnpm = (Get-Command "pnpm" -ErrorAction SilentlyContinue).Source
$runDir = Join-Path $Root "data\run"
$logDir = Join-Path $Root "data\logs"
New-Item -ItemType Directory -Force -Path $runDir, $logDir | Out-Null

if (-not (Test-Path $venvPython)) {
    throw "Python environment is missing. Run .\scripts\setup.ps1 first."
}
if (-not $pnpm) {
    throw "pnpm was not found. Install it with 'corepack enable' then re-run setup."
}

function Test-PortBusy([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

if (Test-PortBusy 8787) { throw "Port 8787 is already in use. Run .\scripts\dev-stop.ps1 first." }
if (Test-PortBusy 1420) { throw "Port 1420 is already in use. Run .\scripts\dev-stop.ps1 first." }

if ($MockObs) {
    $env:BGS_OBS__MODE = "mock"
    Write-Host "OBS mode: mock (no OBS Studio required)" -ForegroundColor Yellow
}
$env:BGS_ENV = "dev"

Write-Host "Starting local API on http://127.0.0.1:8787 ..." -ForegroundColor Cyan
$api = Start-Process -FilePath $venvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8787" `
    -WorkingDirectory (Join-Path $Root "services\local-api") `
    -RedirectStandardOutput (Join-Path $logDir "dev-api.out.log") `
    -RedirectStandardError (Join-Path $logDir "dev-api.err.log") `
    -WindowStyle Hidden -PassThru

Write-Host "Starting Vite UI on http://127.0.0.1:1420 ..." -ForegroundColor Cyan
$web = Start-Process -FilePath $pnpm `
    -ArgumentList "--dir", "apps/desktop", "dev" `
    -WorkingDirectory $Root `
    -RedirectStandardOutput (Join-Path $logDir "dev-web.out.log") `
    -RedirectStandardError (Join-Path $logDir "dev-web.err.log") `
    -WindowStyle Hidden -PassThru

@{ api = $api.Id; web = $web.Id } | ConvertTo-Json | Set-Content -Path (Join-Path $runDir "dev-processes.json") -Encoding UTF8

$deadline = (Get-Date).AddSeconds(90)
$apiReady = $false
$webReady = $false
while ((Get-Date) -lt $deadline -and -not ($apiReady -and $webReady)) {
    if ($api.HasExited) {
        throw "The local API exited early. See data\logs\dev-api.err.log"
    }
    if (-not $apiReady) {
        try {
            $health = Invoke-RestMethod "http://127.0.0.1:8787/api/v1/health" -TimeoutSec 2
            $apiReady = $health.status -eq "ok"
        } catch { }
    }
    if (-not $webReady) {
        try {
            $response = Invoke-WebRequest "http://127.0.0.1:1420/" -UseBasicParsing -TimeoutSec 2
            $webReady = $response.StatusCode -eq 200
        } catch { }
    }
    Start-Sleep -Milliseconds 500
}

if (-not $apiReady) { throw "The local API did not become ready. See data\logs\dev-api.err.log" }
if (-not $webReady) { throw "The Vite UI did not become ready. See data\logs\dev-web.err.log" }

Write-Host ""
Write-Host "Battlegrounds Studio is running" -ForegroundColor Green
Write-Host "  UI  : http://127.0.0.1:1420  (proxying /api to 8787)"
Write-Host "  API : http://127.0.0.1:8787/api/v1/health  (docs: http://127.0.0.1:8787/docs)"
Write-Host "  Logs: data\logs\dev-api.*.log and dev-web.*.log"
Write-Host "  Stop: .\scripts\dev-stop.ps1"

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:1420/"
}
