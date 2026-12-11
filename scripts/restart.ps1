#requires -Version 5.1
<#
.SYNOPSIS
  Restarts the development API and UI, finalizing any active recording first.

.DESCRIPTION
  Stops the capture agent through the API so OBS can finish and close its file,
  then stops the development processes and starts them again.

.EXAMPLE
  .\scripts\restart.ps1

.EXAMPLE
  .\scripts\restart.ps1 -MockObs -NoBrowser
#>
[CmdletBinding()]
param(
    [switch]$MockObs,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

& (Join-Path $PSScriptRoot "dev-stop.ps1")
& (Join-Path $PSScriptRoot "dev-start.ps1") -MockObs:$MockObs -NoBrowser:$NoBrowser
