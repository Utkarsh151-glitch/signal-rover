<#
.SYNOPSIS
  One-time: allow the bridge's Python to receive the ESP32 traffic through Windows Firewall.
  Run from an ADMINISTRATOR PowerShell:  .\tools\allow_firewall.ps1
  Remove again with:                     .\tools\allow_firewall.ps1 -Remove

  Opens, for the bridge venv's python.exe only and only from the local subnet:
    TCP 5006 (ESP32 JSON link), UDP 5005 (link-test echo), TCP 8000 (dashboard from a phone).
  Without this, a hotspot / Wi-Fi marked "Public" silently drops the ESP32 -> 100 % packet loss.
#>
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$python = Join-Path (Split-Path -Parent $PSScriptRoot) 'bridge\.venv\Scripts\python.exe'
$rules = @(
  @{Name = 'SignalRover bridge TCP 5006'; Protocol = 'TCP'; Port = 5006},
  @{Name = 'SignalRover bridge UDP 5005'; Protocol = 'UDP'; Port = 5005},
  @{Name = 'SignalRover dashboard TCP 8000'; Protocol = 'TCP'; Port = 8000}
)
foreach ($r in $rules) {
  Get-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  if (-not $Remove) {
    New-NetFirewallRule -DisplayName $r.Name -Direction Inbound -Action Allow -Program $python `
      -Protocol $r.Protocol -LocalPort $r.Port -RemoteAddress LocalSubnet -Profile Any | Out-Null
    "allowed  $($r.Name)"
  } else {
    "removed  $($r.Name)"
  }
}
