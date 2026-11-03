"""Build a tiny bare-metal PC13 blink .bin for STM32F103 / clones, no compiler needed.

Proves the SWD flash path before the Arduino toolchain is installed.
Pattern: 3 quick flashes, then one long flash (runs on the 8 MHz HSI, timings approximate).

    python tools/make_test_blink.py build/test_blink.bin
"""
import struct
import sys

RCC_APB2ENR = 0x40021018
GPIOC_CRH = 0x40011004
GPIOC_BSRR = 0x40011010
SHORT = 200_000      # ~100 ms at 8 MHz, ~4 cycles per delay iteration
LONG = 1_400_000     # ~700 ms
FLASH_BASE = 0x08000000


class Thumb:
    """Minimal two-pass Thumb-1 assembler: just the instructions this program needs."""

    def __init__(self, origin):
        self.origin = origin
        self.items = []          # (kind, args)
        self.labels = {}
        self.pool = []           # literal values, emitted after code

    def label(self, name):
        self.items.append(("label", name))

    def op(self, kind, *args):
        self.items.append((kind, args))

    def word(self, value):
        self.items.append(("word", (value,)))

    def assemble(self):
        # pass 1: addresses (every instruction is 2 bytes, words 4, pool aligned to 4)
        addr = self.origin
        for kind, args in self.items:
            if kind == "label":
                self.labels[args] = addr
            elif kind == "word":
                addr += 4
            else:
                addr += 2
        pool_base = (addr + 3) & ~3
        literals = []
        for kind, args in self.items:
            if kind == "ldr_lit" and args[1] not in literals:
                literals.append(args[1])
        lit_addr = {v: pool_base + 4 * i for i, v in enumerate(literals)}

        # pass 2: encode
        out = bytearray()
        addr = self.origin
        for kind, args in self.items:
            if kind == "label":
                continue
            if kind == "word":
                out += struct.pack("<I", self._resolve(args[0]))
                addr += 4
                continue
            out += struct.pack("<H", self._encode(kind, args, addr, lit_addr))
            addr += 2
        while (self.origin + len(out)) % 4:
            out += struct.pack("<H", 0xBF00)  # NOP padding
        for value in literals:
            out += struct.pack("<I", self._resolve(value))
        return bytes(out)

    def _resolve(self, value):
        if isinstance(value, str):          # "label|1" -> thumb address of label
            name, _, bit = value.partition("|")
            return self.labels[name] | (1 if bit else 0)
        return value

    def _encode(self, kind, a, addr, lit_addr):
        if kind == "ldr_lit":               # LDR Rt, [PC, #imm]
            rt, value = a
            pc = (addr + 4) & ~3
            off = lit_addr[value] - pc
            assert 0 <= off < 1024 and off % 4 == 0, off
            return 0x4800 | (rt << 8) | (off >> 2)
        if kind == "ldr":                   # LDR Rt, [Rn]
            return 0x6800 | (a[1] << 3) | a[0]
        if kind == "str":                   # STR Rt, [Rn]
            return 0x6000 | (a[1] << 3) | a[0]
        if kind == "movs":                  # MOVS Rd, #imm8
            return 0x2000 | (a[0] << 8) | a[1]
        if kind == "orrs":                  # ORRS Rdn, Rm
            return 0x4300 | (a[1] << 3) | a[0]
        if kind == "ands":                  # ANDS Rdn, Rm
            return 0x4000 | (a[1] << 3) | a[0]
        if kind == "subs":                  # SUBS Rdn, #imm8
            return 0x3800 | (a[0] << 8) | a[1]
        if kind == "blx":                   # BLX Rm
            return 0x4780 | (a[0] << 3)
        if kind == "bx_lr":
            return 0x4770
        if kind in ("bne", "b"):
            off = self.labels[a[0]] - (addr + 4)
            assert off % 2 == 0
            if kind == "bne":
                assert -256 <= off < 256, off
                return 0xD100 | ((off >> 1) & 0xFF)
            assert -2048 <= off < 2048, off
            return 0xE000 | ((off >> 1) & 0x7FF)
        raise ValueError(kind)


def build():
    t = Thumb(FLASH_BASE)
    t.word(0x20005000)          # initial SP (top of 20 KB SRAM)
    t.word("reset|1")           # reset vector
    t.label("reset")
    t.op("ldr_lit", 0, RCC_APB2ENR)
    t.op("ldr", 1, 0)
    t.op("movs", 2, 0x10)       # IOPCEN
    t.op("orrs", 1, 2)
    t.op("str", 1, 0)
    t.op("ldr_lit", 0, GPIOC_CRH)
    t.op("ldr", 1, 0)
    t.op("ldr_lit", 2, 0xFF0FFFFF)
    t.op("ands", 1, 2)
    t.op("ldr_lit", 2, 0x00200000)   # PC13: output 2 MHz push-pull
    t.op("orrs", 1, 2)
    t.op("str", 1, 0)
    t.op("ldr_lit", 0, GPIOC_BSRR)
    t.op("ldr_lit", 3, 1 << 29)      # BR13 -> pin low -> LED on
    t.op("ldr_lit", 4, 1 << 13)      # BS13 -> pin high -> LED off
    t.op("ldr_lit", 7, "delay|1")
    t.label("main")
    t.op("movs", 5, 3)
    t.label("fast")
    t.op("str", 3, 0)
    t.op("ldr_lit", 6, SHORT)
    t.op("blx", 7)
    t.op("str", 4, 0)
    t.op("ldr_lit", 6, SHORT)
    t.op("blx", 7)
    t.op("subs", 5, 1)
    t.op("bne", "fast")
    t.op("str", 3, 0)
    t.op("ldr_lit", 6, LONG)
    t.op("blx", 7)
    t.op("str", 4, 0)
    t.op("ldr_lit", 6, LONG)
    t.op("blx", 7)
    t.op("b", "main")
    t.label("delay")
    t.op("subs", 6, 1)
    t.op("bne", "delay")
    t.op("bx_lr")
    return t.assemble()


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "test_blink.bin"
    data = build()
    with open(path, "wb") as f:
        f.write(data)
    print(f"wrote {path}: {len(data)} bytes")
