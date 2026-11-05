"""Fake ESP32 + STM32 for `server.py --simulate`.

Log-distance path-loss model (n = 2.8) for an access point and a BLE beacon at fixed spots,
an extra wall loss in one corner, and loss / RTT that degrade as RSSI drops. Records are tagged
data_type = "simulated" so they never mix with real measurements.
"""
import asyncio
import math
import random
import time

AP = (6.8, 5.3)        # metres, same corner as the "WI-FI AP" icon on the dashboard map
BEACON = (1.0, 1.2)
WALL_ZONE = ((0.0, 2.6), (0.0, 2.2))   # x range, y range with ~7 dB extra loss


def path_loss_rssi(pos, src, p0, n=2.8):
    d = max(0.3, math.dist(pos, src))
    rssi = p0 - 10 * n * math.log10(d)
    (x0, x1), (y0, y1) = WALL_ZONE
    if x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1:
        rssi -= 7
    return rssi


class Simulator:
    def __init__(self, emit):
        self.emit = emit
        self.theta = 0.0
        self.busy = False
        self.t0 = time.monotonic()

    def uptime(self):
        return int((time.monotonic() - self.t0) * 1000)

    async def run(self):
        await self.emit({"type": "hello", "fw": 0, "ip": "simulated", "ssid": "SIMULATED",
                         "stm_ok": True, "imu_ok": True, "ble_target": "ROVER-BEACON"})
        while True:
            await asyncio.sleep(0.5)
            self.theta += random.gauss(0, 0.05)
            if not self.busy:
                await self.emit({"type": "live", "wifi_rssi": round(-55 + random.gauss(0, 2)),
                                 "theta": round(self.theta, 2), "uptime": self.uptime(),
                                 "stm_ok": True, "imu_ok": True, "heap": 180000})
            if int(time.monotonic()) % 2 == 0:
                await self.emit({"type": "stm", "line": f"$HB,{self.uptime()},{int(self.theta * 1000)},1*00"})

    async def command(self, cmd):
        if cmd.get("cmd") == "ping":
            await self.emit({"type": "pong", "n": cmd.get("n", 0)})
        elif cmd.get("cmd") == "measure":
            if self.busy:
                await self.emit({"type": "error", "msg": "busy: a measurement is already running"})
                return
            self.busy = True
            try:
                await self.measure(cmd)
            finally:
                self.busy = False

    async def measure(self, cmd):
        seq, x, y = cmd["seq"], cmd["x"], cmd["y"]
        for stage, pct, dt in (("stm", 5, 0.2), ("wifi", 10, 1.0), ("link", 30, 1.5),
                               ("ble", 55, 3.0), ("scan", 80, 1.4), ("stm", 92, 0.1)):
            await self.emit({"type": "progress", "seq": seq, "stage": stage, "pct": pct})
            await asyncio.sleep(dt)

        rssi_true = path_loss_rssi((x, y), AP, -36)
        rssi = [rssi_true + random.gauss(0, 1.8) for _ in range(20)]
        mean = sum(rssi) / len(rssi)
        sd = math.sqrt(sum((r - mean) ** 2 for r in rssi) / (len(rssi) - 1))
        p_loss = min(0.6, 1 / (1 + math.exp((mean + 80) / 3)) + 0.004)
        n_rx = sum(random.random() > p_loss for _ in range(50))
        base = 6 + 0.25 * max(0.0, -55 - mean) ** 1.5
        rtts = [max(2.0, random.gauss(base, 2 + 0.1 * base)) for _ in range(n_rx)]
        rtt = sum(rtts) / len(rtts) if rtts else None
        jit = (math.sqrt(sum((r - rtt) ** 2 for r in rtts) / (len(rtts) - 1))
               if len(rtts) > 1 else None)
        ble_true = path_loss_rssi((x, y), BEACON, -59, n=2.2)
        ble_seen = ble_true > -96
        ble = [ble_true + random.gauss(0, 3.5) for _ in range(random.randint(18, 30))]
        ble_mean = sum(ble) / len(ble)
        self.theta += random.gauss(0, 0.3)

        r2 = lambda v: None if v is None else round(v, 2)
        await self.emit({
            "type": "record", "seq": seq, "ts": cmd.get("ts", int(time.time())), "x": x, "y": y,
            "theta": round(self.theta, 2), "wifi_rssi": round(mean, 1), "wifi_rssi_sd": r2(sd),
            "channel": 6, "bssid": "SI:MU:LA:TE:D0:01",
            "loss_pct": round((50 - n_rx) * 2.0, 1), "n_tx": 50, "n_rx": n_rx,
            "rtt_ms": r2(rtt), "rtt_min": r2(min(rtts)) if rtts else None,
            "rtt_max": r2(max(rtts)) if rtts else None, "jitter_ms": r2(jit),
            "ble_rssi": round(ble_mean, 1) if ble_seen else None,
            "ble_rssi_sd": 3.5 if ble_seen else None, "ble_samples": len(ble) if ble_seen else 0,
            "ble_devices": random.randint(4, 14), "co_channel_aps": random.randint(1, 5),
            "stm_ok": True, "imu_ok": True, "gyro_bias": round(random.gauss(-0.4, 0.02), 3),
            "stm_temp": round(29 + random.gauss(0, 0.3), 1), "battery_v": None,
        })
        await self.emit({"type": "progress", "seq": seq, "stage": "done", "pct": 100})
