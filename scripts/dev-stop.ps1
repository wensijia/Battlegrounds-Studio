#requires -Version 5.1
<#
.SYNOPSIS
  Stops the development API and UI started by dev-start.ps1.

.DESCRIPTION
  Terminates the recorded process trees, then any remaining listener on
  ports 8787 and 1420. Only use this for the development environment.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $Root "data\run\dev-processes.json"
$apiBase = "http://127.0.0.1:8787/api/v1"

# Ask the API to stop the capture agent gracefully first. A hard kill while
# OBS is recording would leave OBS recording with no agent to stop it.
try {
    $status = Invoke-RestMethod -Uri "$apiBase/agent/status" -TimeoutSec 2
    if ($status.running -or $status.active_session_id) {
        Write-Host "Stopping capture agent and finalizing any active recording..."
        Invoke-RestMethod -Method Post -Uri "$apiBase/agent/stop" -TimeoutSec 15 | Out-Null
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Milliseconds 500
            try {
                $current = Invoke-RestMethod -Uri "$apiBase/agent/status" -TimeoutSec 2
                if (-not $current.running) { break }
            } catch { break }
        }
    }
} catch {
    # API may already be down; proceed with the process cleanup below.
}

function Stop-Tree([int]$ProcessId) {
    if ($ProcessId -le 0) { return }
    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $process) { return }
    Write-Host ("Stopping {0} (pid {1})" -f $process.ProcessName, $ProcessId)
    & taskkill.exe /PID $ProcessId /T /F 2>&1 | Out-Null
}

if (Test-Path $pidFile) {
    try {
        $recorded = Get-Content $pidFile -Raw | ConvertFrom-Json
        Stop-Tree ([int]$recorded.api)
        Stop-Tree ([int]$recorded.web)
    } catch {
        Write-Warning "Could not read $pidFile. Falling back to port lookup."
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

foreach ($port in @(8787, 1420)) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($listener in $listeners) {
        Stop-Tree ([int]$listener.OwningProcess)
    }
    if ($listeners) { Write-Host "Port $port released." }
}

Write-Host "Development processes stopped." -ForegroundColor Green
