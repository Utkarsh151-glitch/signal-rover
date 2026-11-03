# Flashing the Blue Pill (verified on this machine, 2026-11-03)

## What we found

| Item | Value |
|---|---|
| Programmer | ST-Link V2 clone, firmware `V2J48S7`, USB `0483:3748` |
| Windows driver | **WinUSB** installed with Zadig 2.9 (the device had no driver before: Device Manager "Code 28") |
| Target | **Clone of STM32F103C8** (most likely a GD32F103-type part) |
| Evidence | CPUID `0x412FC230` (Cortex-M3 r2p0; genuine ST is `0x411FC231`), 96-bit unique ID reads all zeros, 18 KB boot ROM at `0x1FFFB000` (genuine ST has 2 KB at `0x1FFFF000`) |
| SWD DPIDR / DBGMCU IDCODE | `0x1BA01477` / `0x20030410` |
| Flash size register | 128 KB (we build for the 64 KB C8 layout, which is plenty) |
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
3. Old firmware that disabled SWD or sleeps immediately: set BOOT0 = 1, press RESET, flash, then
   BOOT0 = 0 and RESET again.
4. If a later firmware ever sets read-protection: `openocd ... -c "init; reset halt; stm32f1x unlock 0; exit"`,
   then power-cycle. **This erases the whole chip.**
5. Optional: wire ST-Link RST → Blue Pill R and use `-UnderReset` (connect-under-reset).

## Bare-metal test image

`tools/make_test_blink.py` writes a 120-byte PC13 blink (3 quick + 1 long flash) without needing any
compiler. It was the first image that ran on this board (2026-11-03): after reset `pc = 0x08000008`,
`msp = 0x20005000`, and the green PC13 LED showed the pattern.
