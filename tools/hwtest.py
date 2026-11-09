"""Read / drive the rover hardware-test firmware (firmware/rover_hwtest) over SWD with OpenOCD.

  python tools/hwtest.py read                 -> decoded readings
  python tools/hwtest.py motor LEFT RIGHT MS  -> timed motor run (percent, clamped in firmware)
"""
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OCD = ROOT / 'toolchain/openocd/xpack-openocd-0.12.0-7/bin/openocd.exe'
ELF = ROOT / 'signal-rover/firmware/rover_hwtest/build/rover_hwtest.ino.elf'
NM = next(Path.home().glob('AppData/Local/Arduino15/packages/STMicroelectronics/tools/'
                           'xpack-arm-none-eabi-gcc/*/bin/arm-none-eabi-nm.exe'))
BASE = next(int(l.split()[0], 16) for l in
            subprocess.run([str(NM), str(ELF)], capture_output=True, text=True).stdout.splitlines()
            if l.endswith(' hw'))
NWORDS = 50
FIELDS = ('magic uptime_ms loops i2c_idle i2c_count i2c_addrs who imu_ok ax ay az gx gy gz temp '
          'imu_reads imu_errs enc_edges enc_level front_us back_us front_ok front_to back_ok back_to '
          'rx_bytes rx_lines cmd_seq cmd_left cmd_right cmd_ms done_seq motor_on enc_last_run').split()
SIGNED = set('ax ay az gx gy gz temp cmd_left cmd_right'.split())


def ocd(*cmds):
    args = [str(OCD), '-f', 'interface/stlink.cfg', '-c', 'transport select swd', '-c', 'set CPUTAPID 0',
            '-f', 'target/stm32f1x.cfg', '-c', 'adapter speed 950', '-c', 'init']
    for c in cmds:
        args += ['-c', c]
    args += ['-c', 'exit']
    r = subprocess.run(args, capture_output=True, text=True, timeout=30)
    return r.stdout + r.stderr


def read():
    out = ocd(f'mdw {BASE:#x} {NWORDS}')
    words = []
    for line in out.splitlines():
        m = re.match(r'0x[0-9a-f]+:\s+((?:[0-9a-f]{8}\s*)+)$', line.strip())
        if m:
            words += [int(w, 16) for w in m.group(1).split()]
    if len(words) < NWORDS:
        sys.exit('SWD read failed:\n' + out[-800:])
    d = {}
    for i, name in enumerate(FIELDS):
        v = words[i]
        d[name] = struct.unpack('<i', struct.pack('<I', v))[0] if name in SIGNED else v
    raw = b''.join(struct.pack('<I', w) for w in words[len(FIELDS):])
    d['last_rx'] = raw.split(b'\0')[0].decode('ascii', 'replace')
    return d


def motor(left, right, ms):
    seq = read()['cmd_seq'] + 1
    a = BASE + 4 * FIELDS.index('cmd_left')
    ocd(f'mww {a:#x} {left & 0xffffffff:#x}', f'mww {a + 4:#x} {right & 0xffffffff:#x}',
        f'mww {a + 8:#x} {ms}', f'mww {BASE + 4 * FIELDS.index("cmd_seq"):#x} {seq}')


def show(d):
    mm = lambda us: ('NO PULSE (wiring/power)' if not us else
                     'out of range (nothing within ~4 m)' if us > 30000 else f'{us * 343 / 2000 / 10:.1f} cm')
    print(f"magic={d['magic']:#x} uptime={d['uptime_ms'] / 1000:.1f}s loops={d['loops']}")
    addrs = [hex((d['i2c_addrs'] >> (8 * i)) & 0xff) for i in range(min(d['i2c_count'], 4))]
    print(f"I2C: SDA {'high' if d['i2c_idle'] & 1 else 'LOW'}, SCL {'high' if d['i2c_idle'] & 2 else 'LOW'} "
          f"(module pull-ups), devices={d['i2c_count']} {addrs}")
    print(f"MPU: who={d['who']:#x} ok={d['imu_ok']} reads={d['imu_reads']} errs={d['imu_errs']} "
          f"acc=({d['ax']},{d['ay']},{d['az']}) gyro=({d['gx']},{d['gy']},{d['gz']})")
    print(f"Encoder: edges={d['enc_edges']} level={d['enc_level']} last_run_edges={d['enc_last_run']}")
    print(f"Front: {mm(d['front_us'])} ok={d['front_ok']} timeouts={d['front_to']} | "
          f"Back: {mm(d['back_us'])} ok={d['back_ok']} timeouts={d['back_to']}")
    print(f"UART rx: bytes={d['rx_bytes']} lines={d['rx_lines']} last={d['last_rx']!r}")
    print(f"Motor: on={d['motor_on']} cmd_seq={d['cmd_seq']} done={d['done_seq']}")


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'motor':
        motor(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
        time.sleep(int(sys.argv[4]) / 1000 + 0.3)
    show(read())
