#requires -Version 5.1
<#
.SYNOPSIS
  Prints the Battlegrounds Studio environment report.

.DESCRIPTION
  Checks the toolchain used by the local API, the capture agent, the
  desktop UI and the optional Tauri shell. Required tools that are missing
  produce a non-zero exit code. OBS and Rust are optional for API/UI work.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$script:missingRequired = $false

function Get-ToolVersion([string]$Command, [string[]]$Arguments) {
    $found = Get-Command $Command -ErrorAction SilentlyContinue
    if (-not $found) { return $null }
    try {
        $output = & $found.Source @Arguments 2>&1 | Select-Object -First 1
        return [string]$output
    } catch {
        return "installed"
    }
}

function Write-Row([string]$Name, [string]$Status, [bool]$Required, [string]$Detail) {
    $color = if ($Status -eq "OK") { "Green" } elseif ($Required) { "Red" } else { "Yellow" }
    if ($Status -ne "OK" -and $Required) { $script:missingRequired = $true }
    $label = if ($Required) { "$Name (required)" } else { "$Name (optional)" }
    Write-Host ("{0,-28} {1,-10} {2}" -f $label, $Status, $Detail) -ForegroundColor $color
}

Write-Host "Battlegrounds Studio environment check" -ForegroundColor Yellow
Write-Host ("Repository : {0}" -f $Root)
Write-Host ("Date       : {0}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Write-Host ""

$python = Get-ToolVersion "python" @("--version")
if ($python) {
    $versionOk = (& python -c "import sys; print(1 if sys.version_info >= (3, 12) else 0)").Trim() -eq "1"
    Write-Row "Python" $(if ($versionOk) { "OK" } else { "OLD" }) $true $python
} else {
    Write-Row "Python" "MISSING" $true "Install Python 3.12+ and add it to PATH"
}

$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $venvVersion = (& $venvPython --version) 2>&1
    Write-Row "Python venv" "OK" $false ([string]$venvVersion + " at .venv")
} else {
    Write-Row "Python venv" "MISSING" $false "Run .\scripts\setup.ps1"
}

$node = Get-ToolVersion "node" @("--version")
Write-Row "Node.js" $(if ($node) { "OK" } else { "MISSING" }) $true $(if ($node) { $node } else { "Install Node.js 20 LTS" })

$pnpm = Get-ToolVersion "pnpm" @("--version")
Write-Row "pnpm" $(if ($pnpm) { "OK" } else { "MISSING" }) $true $(if ($pnpm) { $pnpm } else { "corepack enable" })

$ffmpeg = Get-ToolVersion "ffmpeg" @("-version")
Write-Row "FFmpeg" $(if ($ffmpeg) { "OK" } else { "MISSING" }) $true $(if ($ffmpeg) { $ffmpeg } else { "winget install Gyan.FFmpeg" })

$ffprobe = Get-ToolVersion "ffprobe" @("-version")
Write-Row "ffprobe" $(if ($ffprobe) { "OK" } else { "MISSING" }) $true $(if ($ffprobe) { $ffprobe } else { "Ships with FFmpeg" })

$cargo = Get-ToolVersion "cargo" @("--version")
Write-Row "Rust / cargo" $(if ($cargo) { "OK" } else { "MISSING" }) $false $(if ($cargo) { $cargo } else { "Needed only to compile the Tauri shell: https://rustup.rs" })

$obsCandidates = @(
    "$env:ProgramFiles\obs-studio\bin\64bit\obs64.exe",
    "${env:ProgramFiles(x86)}\obs-studio\bin\64bit\obs64.exe"
)
$obs = $obsCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
Write-Row "OBS Studio" $(if ($obs) { "OK" } else { "MISSING" }) $false $(if ($obs) { $obs } else { "Optional; mock OBS mode works without it" })

$hearthstone = Get-Process -Name "Hearthstone" -ErrorAction SilentlyContinue
Write-Row "Hearthstone" $(if ($hearthstone) { "RUNNING" } else { "NOT RUNNING" }) $false $(if ($hearthstone) { "pid $($hearthstone[0].Id)" } else { "Start the game to test capture" })

Write-Host ""
$apiPort = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
$webPort = Get-NetTCPConnection -LocalPort 1420 -State Listen -ErrorAction SilentlyContinue
Write-Host ("Local API 8787 : {0}" -f $(if ($apiPort) { "listening (pid $($apiPort[0].OwningProcess))" } else { "free" }))
Write-Host ("Vite UI 1420   : {0}" -f $(if ($webPort) { "listening (pid $($webPort[0].OwningProcess))" } else { "free" }))

$dataRoot = Join-Path $Root "data"
if (Test-Path (Join-Path $dataRoot "battlegrounds.db")) {
    $size = [math]::Round((Get-Item (Join-Path $dataRoot "battlegrounds.db")).Length / 1KB, 1)
    Write-Host ("Database       : data\battlegrounds.db ({0} KB)" -f $size)
} else {
    Write-Host "Database       : not created yet (the API migrates on first start)"
}

Write-Host ""
if ($script:missingRequired) {
    Write-Host "Required tools are missing. Run .\scripts\setup.ps1 after installing them." -ForegroundColor Red
    exit 1
}
Write-Host "Environment is ready for local capture." -ForegroundColor Green
exit 0
