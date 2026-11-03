<#
.SYNOPSIS
  Flash a .bin to the Blue Pill (STM32F103 / clone) at 0x08000000 over SWD, verify, reset.

.EXAMPLE
  .\tools\flash_stm32.ps1 firmware\stm32_blink\build\stm32_blink.ino.bin
  .\tools\flash_stm32.ps1 -Sketch firmware\stm32_blink          # compile with arduino-cli first
  .\tools\flash_stm32.ps1 app.bin -Tool stflash                  # use st-flash instead of OpenOCD
  .\tools\flash_stm32.ps1 app.bin -UnderReset                    # needs ST-Link RST -> Blue Pill R wire

.NOTES
  OpenOCD is the default: it accepts clone chips (CPUTAPID 0). Tools are looked up in
  $env:OPENOCD / $env:STFLASH, then PATH, then ..\toolchain\ next to this repo.
#>
param(
  [Parameter(Position = 0)][string]$Bin,
  [string]$Sketch,
  [ValidateSet('openocd', 'stflash')][string]$Tool = 'openocd',
  [int]$SpeedKHz = 400,
  [switch]$UnderReset,
  [string]$Fqbn = 'STMicroelectronics:stm32:GenF1:pnum=BLUEPILL_F103C8,upload_method=OpenOCDSTLink,xserial=generic,usb=none,xusb=FS,opt=osstd,dbg=none,rtlib=nano'
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$toolchain = Join-Path (Split-Path -Parent $repo) 'toolchain'

function Find-Tool([string]$envName, [string]$exe, [string]$pattern) {
  $fromEnv = [Environment]::GetEnvironmentVariable($envName)
  if ($fromEnv -and (Test-Path $fromEnv)) { return $fromEnv }
  $cmd = Get-Command $exe -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  $hit = Get-ChildItem -Path $toolchain -Recurse -Filter $exe -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -like $pattern } | Select-Object -First 1
  if ($hit) { return $hit.FullName }
  throw "$exe not found (set `$env:$envName or put it on PATH)."
}

# OpenOCD logs to stderr; Windows PowerShell 5.1 would turn that into errors under 'Stop'.
function Invoke-Native([string]$exe, [string[]]$exeArgs) {
  $ErrorActionPreference = 'Continue'
  & $exe @exeArgs 2>&1 | ForEach-Object { "$_" }
}

if ($Sketch) {
  $acli = Find-Tool 'ARDUINO_CLI' 'arduino-cli.exe' '*arduino-cli*'
  $sketchDir = (Resolve-Path $Sketch).Path
  $outDir = Join-Path $sketchDir 'build'
  Write-Host "== compiling $sketchDir"
  Invoke-Native $acli @('compile', '--fqbn', $Fqbn, '--output-dir', $outDir, $sketchDir)
  if ($LASTEXITCODE -ne 0) { throw "compile failed ($LASTEXITCODE)" }
  $Bin = Join-Path $outDir ((Split-Path -Leaf $sketchDir) + '.ino.bin')
}
if (-not $Bin) { throw 'Give a .bin path or -Sketch <folder>.' }
$binPath = (Resolve-Path $Bin).Path
Write-Host ("== flashing {0} ({1} bytes) with {2}" -f $binPath, (Get-Item $binPath).Length, $Tool)

if ($Tool -eq 'openocd') {
  $ocd = Find-Tool 'OPENOCD' 'openocd.exe' '*openocd*\bin\*'
  # Tcl needs forward slashes and braces around paths with spaces.
  $tclBin = '{' + ($binPath -replace '\\', '/') + '}'
  $ocdArgs = @('-f', 'interface/stlink.cfg', '-c', 'transport select swd', '-c', 'set CPUTAPID 0',
               '-f', 'target/stm32f1x.cfg', '-c', "adapter speed $SpeedKHz")
  if ($UnderReset) { $ocdArgs += @('-c', 'reset_config srst_only srst_nogate connect_assert_srst') }
  $ocdArgs += @('-c', "program $tclBin 0x08000000 verify reset exit")
  Invoke-Native $ocd $ocdArgs
} else {
  $stf = Find-Tool 'STFLASH' 'st-flash.exe' '*stlink*\bin\*'
  $stArgs = @('--freq', "${SpeedKHz}k")
  if ($UnderReset) { $stArgs += '--connect-under-reset' }
  Invoke-Native $stf ($stArgs + @('--reset', 'write', $binPath, '0x08000000'))
}
if ($LASTEXITCODE -ne 0) { throw "flash failed ($LASTEXITCODE)" }
Write-Host '== flash OK (verified, target reset)'
