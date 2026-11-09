"""Generate docs/Blue_Pill_Flashing_Guide.pdf (reportlab)."""
import sys
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

OUT = sys.argv[1]
INK = colors.HexColor("#1d2420")
MUTED = colors.HexColor("#5d6a63")
ACCENT = colors.HexColor("#0d7c74")
WARN = colors.HexColor("#b4540b")
WARNBG = colors.HexColor("#fbeedd")
LINE = colors.HexColor("#c9d3cc")
CODEBG = colors.HexColor("#f1f4f2")

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=22, leading=26,
                    textColor=INK, alignment=TA_LEFT, spaceAfter=4)
SUB = ParagraphStyle("SUB", parent=ss["Normal"], fontSize=10.5, leading=14, textColor=MUTED, spaceAfter=10)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=14, leading=18,
                    textColor=ACCENT, spaceBefore=12, spaceAfter=5)
BODY = ParagraphStyle("BODY", parent=ss["Normal"], fontSize=10, leading=14, textColor=INK, spaceAfter=5)
SMALL = ParagraphStyle("SMALL", parent=BODY, fontSize=8.8, leading=12, textColor=MUTED)
CELL = ParagraphStyle("CELL", parent=BODY, fontSize=9, leading=12, spaceAfter=0)
CELLB = ParagraphStyle("CELLB", parent=CELL, fontName="Helvetica-Bold")
STEP = ParagraphStyle("STEP", parent=BODY, leftIndent=16, bulletIndent=2, spaceAfter=4)
CODE = ParagraphStyle("CODE", fontName="Courier", fontSize=8.3, leading=10.6, textColor=INK,
                      backColor=CODEBG, borderPadding=(5, 6, 5, 6), leftIndent=6, rightIndent=6,
                      spaceBefore=4, spaceAfter=8)


def p(text, style=BODY):
    return Paragraph(text, style)


def steps(items):
    return [Paragraph(t, STEP, bulletText=f"{i}.") for i, t in enumerate(items, 1)]


def code(text):
    return Preformatted(text, CODE)


def box(text, kind="warn"):
    bg, edge = (WARNBG, WARN) if kind == "warn" else (colors.HexColor("#e3f1ee"), ACCENT)
    t = Table([[Paragraph(text, CELL)]], colWidths=[170 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("BOX", (0, 0), (-1, -1), 0.8, edge),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def table(rows, widths, header=True):
    data = [[Paragraph(c, CELLB if (header and r == 0) else CELL) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eee9")))
    t.setStyle(TableStyle(style))
    return t


def wiring_drawing():
    d = Drawing(170 * mm, 62 * mm)
    W = 170 * mm
    # ST-Link stick
    d.add(Rect(4 * mm, 14 * mm, 52 * mm, 36 * mm, rx=6, ry=6, fillColor=colors.HexColor("#2b62c4"), strokeColor=None))
    d.add(String(30 * mm, 44 * mm, "ST-Link V2", fontName="Helvetica-Bold", fontSize=10, fillColor=colors.white, textAnchor="middle"))
    d.add(String(30 * mm, 39 * mm, "(read labels on the case)", fontName="Helvetica", fontSize=6.5, fillColor=colors.white, textAnchor="middle"))
    # Blue Pill
    d.add(Rect(W - 64 * mm, 8 * mm, 60 * mm, 46 * mm, rx=4, ry=4, fillColor=colors.HexColor("#1d5fae"), strokeColor=None))
    d.add(String(W - 34 * mm, 47 * mm, "Blue Pill", fontName="Helvetica-Bold", fontSize=10, fillColor=colors.white, textAnchor="middle"))
    d.add(String(W - 34 * mm, 12 * mm, "4-pin SWD header (end of the board)", fontName="Helvetica", fontSize=6.5, fillColor=colors.white, textAnchor="middle"))
    wires = [("3.3V", "3.3", "#ef8a17", "only if nothing else powers it"),
             ("SWDIO", "IO / DIO", "#e8b912", ""),
             ("SWCLK", "CLK / DCLK", "#23a55a", ""),
             ("GND", "GND", "#1b1b1b", "")]
    for i, (a, b, col, note) in enumerate(wires):
        y = (36 - i * 6.5) * mm
        x0, x1 = 56 * mm, W - 64 * mm
        d.add(Rect(48 * mm, y - 2 * mm, 8 * mm, 4 * mm, fillColor=colors.HexColor("#d6a630"), strokeColor=None))
        d.add(String(46 * mm, y - 1.2 * mm, a, fontName="Helvetica-Bold", fontSize=7.5, fillColor=colors.white, textAnchor="end"))
        d.add(Line(x0, y, x1, y, strokeColor=colors.HexColor(col), strokeWidth=2.6))
        d.add(Rect(x1, y - 2 * mm, 8 * mm, 4 * mm, fillColor=colors.HexColor("#d6a630"), strokeColor=None))
        d.add(String(x1 + 10 * mm, y - 1.2 * mm, b, fontName="Helvetica-Bold", fontSize=7.5, fillColor=colors.white))
        if note:
            d.add(String((x0 + x1) / 2, y + 1.6 * mm, note, fontName="Helvetica-Oblique", fontSize=6.5, fillColor=WARN, textAnchor="middle"))
    d.add(String(W / 2, 2 * mm, "Jumpers: BOOT0 = 0, BOOT1 = 0.   Red PWR LED on the Blue Pill must light up.",
                 fontName="Helvetica", fontSize=8, fillColor=INK, textAnchor="middle"))
    return d


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(20 * mm, 10 * mm, "Blue Pill flashing guide - verified on a GD32-type clone + ST-Link V2 clone, Windows 11, Arduino IDE 2.3 / STM32 core 3.0.0")
    canvas.drawRightString(190 * mm, 10 * mm, f"page {doc.page}")
    canvas.restoreState()


story = []
story += [p("Flashing an STM32 Blue Pill with an ST-Link V2 on Windows", H1),
          p("A step-by-step recipe that worked on a board that \"never flashed\". Follow the steps in order; "
            "most failures are the USB driver, a swapped wire, or the wrong upload method.", SUB)]

story += [p("Why it usually fails", H2),
          table([["Cause", "What you see", "Fix in this guide"],
                 ["ST-Link has <b>no USB driver</b>", "Device Manager: \"STM32 STLink\" with a yellow warning (Code 28). Tools say \"no ST-Link found\".", "Step 2 (Zadig, WinUSB)"],
                 ["Board is a <b>clone chip</b> (GD32, CKS32, APM32...)", "STM32CubeProgrammer refuses it or reports an unknown device.", "Step 3: use <b>OpenOCD</b>, not CubeProgrammer"],
                 ["<b>SWDIO and SWCLK swapped</b>", "\"unable to connect to the target\", target voltage OK.", "Step 1: read the labels on the ST-Link case"],
                 ["Old firmware disabled SWD / sleeps", "Connects sometimes, or never after the first flash.", "Troubleshooting: BOOT0 = 1 trick"]],
                [48, 70, 52]),
          Spacer(1, 4)]

story += [p("What you need", H2),
          table([["Item", "Notes"],
                 ["Blue Pill (STM32F103C8T6 or clone)", "Two yellow jumpers BOOT0 / BOOT1, 4-pin SWD header at one end."],
                 ["ST-Link V2 (clone is fine)", "USB stick with a 10-pin header; pin names printed on the case."],
                 ["4 female-female jumper wires", ""],
                 ["Arduino IDE 2.x", "arduino.cc/en/software (free)."],
                 ["Zadig 2.9", "zadig.akeo.ie (free, signed by Akeo Consulting). Only needed if the driver is missing."]],
                [62, 108])]

story += [PageBreak(), p("Step 1 - Wire the ST-Link to the Blue Pill", H2), wiring_drawing(), Spacer(1, 4),
          table([["ST-Link pin (label on case)", "Blue Pill SWD header", "Note"],
                 ["SWDIO", "IO (sometimes DIO)", ""],
                 ["SWCLK", "CLK (sometimes DCLK)", "Most common mistake: swapping SWDIO / SWCLK"],
                 ["GND", "GND", ""],
                 ["3.3V", "3.3", "Only if the Blue Pill gets no power from anywhere else"]],
                [52, 50, 68]),
          Spacer(1, 6),
          box("<b>Never connect two 3.3 V sources.</b> If the Blue Pill is also powered from its own USB port "
              "or from another board, leave the ST-Link 3.3V wire OFF and keep only GND, SWDIO and SWCLK."),
          Spacer(1, 4),
          *steps(["Set both jumpers to <b>0</b> (BOOT0 = 0, BOOT1 = 0).",
                  "Plug the ST-Link into the PC. The red PWR LED on the Blue Pill must be on.",
                  "Pin order differs between ST-Link clones - never copy a photo, read the case."])]

story += [p("Step 2 - Check (and fix) the ST-Link driver", H2),
          *steps(["Open <b>Device Manager</b> (right-click Start). Find <b>STM32 STLink</b> (under \"Universal Serial Bus devices\" or \"Other devices\").",
                  "<b>No warning icon?</b> The driver is fine - go to Step 3.",
                  "<b>Yellow warning / \"Code 28\"?</b> Run <b>zadig-2.9.exe</b> and click <b>Yes</b> on the UAC prompt.",
                  "In Zadig choose <b>STM32 STLink</b> in the drop-down (if missing: Options -> List All Devices). "
                  "Check the USB ID reads <b>0483 3748</b>.",
                  "Right of the green arrow select <b>WinUSB</b>, click <b>Install Driver</b>, wait for \"installed successfully\" (30-60 s).",
                  "Device Manager now shows STM32 STLink without a warning, using driver WinUSB."]),
          box("WinUSB works with OpenOCD (what the Arduino IDE uses below) and st-flash. "
              "STM32CubeProgrammer will NOT see the ST-Link with this driver - that is fine, we don't use it. "
              "(ST's own driver STSW-LINK009 from st.com also works with everything, but needs an ST account.)", "info")]

story += [PageBreak(), p("Step 3 - Arduino IDE settings", H2),
          *steps(["File -> Preferences -> <b>Additional boards manager URLs</b>, add:",]),
          code("https://github.com/stm32duino/BoardManagerFiles/raw/main/package_stmicroelectronics_index.json"),
          *[Paragraph(t, STEP, bulletText=f"{i}.") for i, t in enumerate([
              "Boards Manager -> search <b>STM32</b> -> install <b>STM32 MCU based boards</b> by STMicroelectronics (3.0.0 or newer; large download).",
              "Set the Tools menu exactly like this:"], 2)],
          table([["Tools menu", "Setting"],
                 ["Board", "STM32 MCU based boards -> <b>Generic STM32F1 series</b>"],
                 ["Board part number", "<b>BluePill F103C8</b>"],
                 ["U(S)ART support", "Enabled (generic 'Serial')"],
                 ["USB support (if available)", "None"],
                 ["Optimize", "Smallest (-Os default)"],
                 ["<b>Upload method</b>", "<b>OpenOCD STLink (SWD)</b>   - NOT \"STM32CubeProgrammer (SWD)\""],
                 ["Port", "not needed for SWD"]],
                [55, 115]),
          Spacer(1, 4),
          box("The key setting is <b>Upload method = OpenOCD STLink (SWD)</b>. It uses the OpenOCD that comes with the "
              "STM32 core, works with the WinUSB driver and accepts clone chips. Older STM32 cores (2.x) do not have "
              "this option - update the core, or use the command-line method on the next page.", "info")]

story += [p("Step 4 - Test with a blink sketch", H2),
          code("void setup() { pinMode(PC13, OUTPUT); }\n"
               "void loop() {               // PC13 LED is active-low\n"
               "  digitalWrite(PC13, LOW);  delay(80);    // on\n"
               "  digitalWrite(PC13, HIGH); delay(120);   // off\n"
               "  digitalWrite(PC13, LOW);  delay(80);\n"
               "  digitalWrite(PC13, HIGH); delay(900);   // double blink, then pause\n"
               "}"),
          p("Click <b>Upload</b>. A good upload ends with:"),
          code("** Programming Started **\n** Programming Finished **\n** Verify Started **\n** Verified OK **\n** Resetting Target **"),
          p("The small green LED next to \"PC13\" now double-blinks. Use an unusual pattern like this one so you can be "
            "sure it is <i>your</i> code and not the factory blink.")]

story += [p("If the IDE upload fails: command-line OpenOCD", H2),
          p("This works for clones with a non-standard ID too. In the IDE use <b>Sketch -> Export Compiled Binary</b>; "
            "the <b>.bin</b> appears in a <i>build</i> folder inside the sketch folder. Then in PowerShell:"),
          code('$ocd = Join-Path $env:LOCALAPPDATA `\n'
               '  "Arduino15\\packages\\STMicroelectronics\\tools\\xpack-openocd\\0.12.0-6\\bin\\openocd.exe"\n'
               '& $ocd -f interface/stlink.cfg -c "transport select swd" -c "set CPUTAPID 0" `\n'
               '       -f target/stm32f1x.cfg -c "adapter speed 400" `\n'
               '       -c "program {C:/path/to/sketch.ino.bin} 0x08000000 verify reset exit"'),
          p("Notes: use forward slashes inside <b>{ }</b>; the version folder (0.12.0-6) may differ - check it in Explorer. "
            "<b>set CPUTAPID 0</b> makes OpenOCD accept any chip ID (CKS32 clones report 0x2BA01477). "
            "Many old tutorials say <b>transport select hla_swd</b> - with OpenOCD 0.12 that fails with "
            "\"Debug adapter doesn't support 'hla_swd' transport\"; use <b>swd</b>."),
          p("Just probe the chip (read-only) - shows chip ID, flash size and read protection:", BODY),
          code('& $ocd -f interface/stlink.cfg -c "transport select swd" -c "set CPUTAPID 0" `\n'
               '       -f target/stm32f1x.cfg `\n'
               '       -c "init; reset halt; flash probe 0; stm32f1x options_read 0; exit"')]

story += [p("Troubleshooting", H2),
          table([["Message / symptom", "Meaning", "What to do"],
                 ["\"open failed\" / \"no ST-Link detected\" / LIBUSB errors", "Driver missing or wrong", "Step 2. Unplug/replug the ST-Link. Try another USB port."],
                 ["Target voltage 0 V or ~0.5 V", "Blue Pill not powered, or GND missing", "Check the 3.3V and GND wires; PWR LED must be on."],
                 ["\"unable to connect to the target\", \"init mode failed\"", "SWD wires wrong, or firmware blocks SWD", "Swap SWDIO/SWCLK check. Then: <b>hold RESET</b>, start upload, release RESET after ~1 s."],
                 ["Upload ends with \"Fail reading CTRL/STAT\", then every try says \"unable to connect\" (even BOOT0 = 1)", "The ST-Link lost sync, the board is fine", "<b>Unplug and replug the ST-Link</b> (or run st-info --probe), then upload again."],
                 ["Connects once, never again", "Your program disabled SWD (PA13/PA14 reused) or sleeps", "Set <b>BOOT0 = 1</b>, press RESET, upload, then BOOT0 = 0 and RESET."],
                 ["\"UNEXPECTED idcode\" / \"Cortex-M3 r2p0\"", "Clone chip", "Command-line method with <b>set CPUTAPID 0</b>."],
                 ["\"device is read protected\" / RDP level 1", "Chip is locked", "OpenOCD: <b>stm32f1x unlock 0</b>, then power-cycle. <b>This erases the whole chip.</b>"],
                 ["Upload OK but LED doesn't blink", "Booting from the wrong place", "BOOT0 must be 0, then press RESET."],
                 ["CubeProgrammer: \"No ST-Link detected\"", "WinUSB (Zadig) driver", "Expected - use OpenOCD, or install ST's STSW-LINK009 driver."]],
                [52, 46, 72]),
          Spacer(1, 6),
          p("How we confirmed the fix on the original board: before installing the driver, Device Manager showed Code 28 "
            "and every tool reported 0 programmers. After Zadig/WinUSB, OpenOCD read the chip (a GD32-type clone, read "
            "protection off, flash was still blank - nothing had ever been written), then programmed and verified it, "
            "and the Arduino IDE's own Upload button worked with \"OpenOCD STLink (SWD)\".", SMALL)]

doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=16 * mm,
                        bottomMargin=18 * mm, title="Flashing an STM32 Blue Pill with an ST-Link V2",
                        author="Signal Rover project")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT)
