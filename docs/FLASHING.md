# Flashing the Blue Pill (verified on this machine, 2026-11-03)

## What we found

| Item | Value |
|---|---|
| Programmer | ST-Link V2 clone, firmware `V2J48S7`, USB `0483:3748` |
| Windows driver | **WinUSB** installed with Zadig 2.9 (the device had no driver before: Device Manager "Code 28") |
| Target | **Clone of STM32F103C8** (most likely a GD32F103-type part) |
| Evidence | CPUID `0x412FC230` (Cortex-M3 r2p0; genuine ST is `0x411FC231`), 96-bit unique ID reads all zeros, 18 KB boot ROM at `0x1FFFB000` (genuine ST has 2 KB at `0x1FFFF000`) |
| SWD DPIDR / DBGMCU IDCODE | `0x1BA01477` / `0x20030410` |
| Flash size | register says 128 KB, and **all 128 KB is real**: random test data written at `0x08010000` and `0x0801FC00` verified, then erased again. We still build for the 64 KB C8 layout (plenty); switch to *BluePill F103CB (or C8 with 128k)* if a sketch ever outgrows it |
| Read protection | **off** (RDP level 0), no write protection — no unlock / mass erase was needed |
| Flash before first program | blank — earlier attempts never wrote anything |

Root cause of "it never flashes": the ST-Link had **no USB driver**, so no tool could open it.
STM32CubeProgrammer additionally tends to refuse clone chips. OpenOCD with `set CPUTAPID 0`
works with this chip.

## Wiring (ST-Link V2 → Blue Pill 4-pin SWD header)

| ST-Link (label on case) | Blue Pill header |
|---|---|
| SWDIO | IO / DIO |
| SWCLK | CLK / DCLK |
| GND | GND |
| 3.3V | 3.3 — **only** when nothing else powers the Blue Pill |

- When the Blue Pill gets power from its own USB port or from the ESP32, **remove the ST-Link 3.3V wire**
  (keep GND, SWDIO, SWCLK).
- Jumpers: BOOT0 = 0, BOOT1 = 0. (SWD flashing works with either BOOT0 setting, but the program only
  runs after reset with BOOT0 = 0.)
- Most common mistake: SWDIO and SWCLK swapped. The pin order differs between ST-Link clones — always
  read the labels on the case.

## Toolchain (inside the project folder)

```
C:\logic analyzer\toolchain\
  openocd\xpack-openocd-0.12.0-7\bin\openocd.exe     <- used for flashing
  stlink\stlink-1.9.0-x86_64-w64-mingw32\bin\        <- st-info / st-flash (backup)
  arduino-cli\arduino-cli.exe                        <- builds sketches (same cores as Arduino IDE)
  zadig\zadig-2.9.exe                                <- the driver installer used once
```

## Arduino IDE 2.x settings (verified: upload works with the IDE's own Upload button)

Boards Manager URL (File → Preferences → Additional boards manager URLs):
`https://github.com/stm32duino/BoardManagerFiles/raw/main/package_stmicroelectronics_index.json`
then Boards Manager → install **STM32 MCU based boards** (STMicroelectronics, we use **3.0.0**).

| Tools menu | Setting |
|---|---|
| Board | STM32 MCU based boards → **Generic STM32F1 series** |
| Board part number | **BluePill F103C8** |
| U(S)ART support | **Enabled (generic 'Serial')** |
| USB support (if available) | **None** |
| USB speed | Low/Full Speed |
| Optimize | **Smallest (-Os default)** |
| Debug symbols and core logs | None |
| C Runtime Library | Newlib Nano (default) |
| Upload method | **OpenOCD STLink (SWD)** |
| Port | not needed for SWD |

Then press **Upload**. Expected end of the output: `** Verified OK **`, `** Resetting Target **`.

- Do **not** pick "STM32CubeProgrammer (SWD)": CubeProgrammer is not installed, and it does not work with
  the Zadig WinUSB driver anyway. "OpenOCD STLink (SWD)" uses the OpenOCD that ships with the core.
- The STM32 core's OpenOCD recipe works unmodified on this clone because its SWD DPIDR (`0x1BA01477`)
  is the same as a genuine STM32F1.
- Command-line equivalent (same core, same result):

```powershell
$fqbn = 'STMicroelectronics:stm32:GenF1:pnum=BLUEPILL_F103C8,upload_method=OpenOCDSTLink,xserial=generic,usb=none,xusb=FS,opt=osstd,dbg=none,rtlib=nano'
..\toolchain\arduino-cli\arduino-cli.exe compile --fqbn $fqbn --output-dir firmware\stm32_blink\build firmware\stm32_blink
..\toolchain\arduino-cli\arduino-cli.exe upload  --fqbn $fqbn --input-dir  firmware\stm32_blink\build firmware\stm32_blink
```

- Backup if the IDE upload ever fails: Sketch → **Export Compiled Binary**, then
  `.\tools\flash_stm32.ps1 firmware\<sketch>\build\...\<sketch>.ino.bin`.

Verified 2026-11-03: `firmware/stm32_blink` (double-blink heartbeat on PC13) uploaded with
`upload_method=OpenOCDSTLink` and the LED showed the new pattern.

## Flash a .bin

```powershell
cd "C:\logic analyzer\signal-rover"
.\tools\flash_stm32.ps1 path\to\firmware.bin            # OpenOCD: program + verify + reset
.\tools\flash_stm32.ps1 path\to\firmware.bin -Tool stflash
.\tools\flash_stm32.ps1 -Sketch firmware\stm32_blink     # compile with arduino-cli, then flash
```

The raw OpenOCD command the script runs:

```
openocd -f interface/stlink.cfg -c "transport select swd" -c "set CPUTAPID 0" ^
        -f target/stm32f1x.cfg -c "adapter speed 400" ^
        -c "program {C:/path/firmware.bin} 0x08000000 verify reset exit"
```

Expected output ends with `** Verified OK **`, `** Resetting Target **`.
`-Tool stflash` was also verified ("Flash written and verified! jolly good!"); its harmless
"Soft reset failed: error write to AIRCR" during `st-info --probe` can be ignored.

Note: this OpenOCD build (0.12.0+dev) uses the new `st-link` adapter driver, so the old
`transport select hla_swd` from many tutorials fails with "Debug adapter doesn't support 'hla_swd'
transport". Use `transport select swd`.

## Probe the chip (diagnostics)

```
openocd -f interface/stlink.cfg -c "transport select swd" -c "set CPUTAPID 0" -f target/stm32f1x.cfg ^
        -c "init; reset halt; flash probe 0; stm32f1x options_read 0; exit"
st-info --probe
```

## If it stops working

1. Device Manager → "STM32 STLink" must show no warning and use driver *WinUSB*.
   If not, run `toolchain\zadig\zadig-2.9.exe` → select *STM32 STLink* → WinUSB → Install Driver.
2. `st-info --probe` must print a chip id (`0x410`) and a target voltage near 3.2 V.
   0 V = Blue Pill not powered / GND missing. "Found 0 stlink programmers" = driver problem.
3. **ST-Link stuck after an upload** (seen 2026-11-09 on the second Blue Pill): the upload ends with
   `Fail reading CTRL/STAT register. Force reconnect` / `DP initialisation failed`, and afterwards every
   OpenOCD run says `init mode failed (unable to connect to the target)` — even with BOOT0 = 1 — while the
   target voltage still reads ~3.2 V. The board is fine; the ST-Link lost sync. Run `st-info --probe` once
   (or unplug/replug the ST-Link) and OpenOCD connects again.
4. Old firmware that disabled SWD or sleeps immediately: set BOOT0 = 1, press RESET, flash, then
   BOOT0 = 0 and RESET again.
5. If a later firmware ever sets read-protection: `openocd ... -c "init; reset halt; stm32f1x unlock 0; exit"`,
   then power-cycle. **This erases the whole chip.**
6. Optional: wire ST-Link RST → Blue Pill R and use `-UnderReset` (connect-under-reset).

## Bare-metal test image

`tools/make_test_blink.py` writes a 120-byte PC13 blink (3 quick + 1 long flash) without needing any
compiler. It was the first image that ran on this board (2026-11-03): after reset `pc = 0x08000008`,
`msp = 0x20005000`, and the green PC13 LED showed the pattern.
