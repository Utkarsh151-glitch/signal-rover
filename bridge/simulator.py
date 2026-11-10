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
ROOM = (7.6, 6.2)      # walls of the simulated room (for the front ultrasonic)
START = (1.0, 1.0)     # where the simulated rover starts, facing +x


def path_loss_rssi(pos, src, p0, n=2.8):
    d = max(0.3, math.dist(pos, src))
    rssi = p0 - 10 * n * math.log10(d)
    (x0, x1), (y0, y1) = WALL_ZONE
    if x0 <= pos[0] <= x1 and y0 <= pos[1] <= y1:
        rssi -= 7
    return rssi


def front_distance(x, y, th):
    """Distance from (x, y) along heading th to the room walls (like the HC-SR04), None beyond 4 m."""
    dx, dy = math.cos(th), math.sin(th)
    hits = []
    if dx > 1e-6: hits.append((ROOM[0] - x) / dx)
    if dx < -1e-6: hits.append(-x / dx)
    if dy > 1e-6: hits.append((ROOM[1] - y) / dy)
    if dy < -1e-6: hits.append(-y / dy)
    d = min(h for h in hits if h >= 0) if hits else None
    return None if d is None or d > 4.0 else d


class Simulator:
    def __init__(self, emit):
        self.emit = emit
        self.theta = 0.0
        self.busy = False
        self.t0 = time.monotonic()
        # remote-control rover
        self.pos = list(START)
        self.th = 0.0                    # radians, room frame
        self.origin = (START[0], START[1], 0.0)
        self.cmd = (0, 0)
        self.cmd_until = 0.0
        self.auto = {"on": False, "thr": 3.0, "min": 0.3, "max": 1.5}
        self.ema = None
        self.mark = None
        self.quick_busy = False

    def pose(self):
        ox, oy, oth = self.origin
        return self.pos[0] - ox, self.pos[1] - oy, math.degrees(self.th - oth)

    def step(self, dt):
        l, r = self.cmd if time.monotonic() < self.cmd_until else (0, 0)
        front = front_distance(self.pos[0], self.pos[1], self.th)
        blocked = front is not None and front < 0.2
        if blocked and l + r > 0:
            l = r = 0
        v = (l + r) / 200 * 0.45          # m/s at 100 %
        w = (r - l) / 100 * 2.2           # rad/s
        self.th += w * dt
        self.pos[0] = min(ROOM[0] - 0.05, max(0.05, self.pos[0] + v * math.cos(self.th) * dt))
        self.pos[1] = min(ROOM[1] - 0.05, max(0.05, self.pos[1] + v * math.sin(self.th) * dt))
        return (l or r), blocked, front

    async def auto_check(self):
        rssi = path_loss_rssi(tuple(self.pos), AP, -36) + random.gauss(0, 1.5)
        self.ema = rssi if self.ema is None else self.ema + 0.25 * (rssi - self.ema)
        if not self.auto["on"] or self.busy or self.quick_busy:
            return
        x, y, _ = self.pose()
        why = None
        if self.mark is None:
            why = "first"
        else:
            dist = math.dist((x, y), self.mark[:2])
            if dist >= self.auto["max"]:
                why = "distance"
            elif dist >= self.auto["min"] and abs(self.ema - self.mark[2]) >= self.auto["thr"]:
                why = "rssi"
        if why:
            self.mark = (x, y, self.ema)
            self.quick_busy = True
            asyncio.get_running_loop().create_task(self.quick(x, y, why))

    async def quick(self, x, y, why):
        try:
            await asyncio.sleep(1.2)
            rec = self.fake_record(0, x, y, n_ping=10, ble_n=(4, 8))
            rec.update({"auto": True, "trigger": why, "co_channel_aps": None})
            await self.emit(rec)
        finally:
            self.quick_busy = False

    def uptime(self):
        return int((time.monotonic() - self.t0) * 1000)

    async def run(self):
        await self.emit({"type": "hello", "fw": 0, "ip": "simulated", "ssid": "SIMULATED",
                         "stm_ok": True, "imu_ok": True, "ble_target": "ROVER-BEACON"})
        tick = 0
        while True:
            await asyncio.sleep(0.1)
            tick += 1
            moving, blocked, front = self.step(0.1)
            await self.auto_check()
            if tick % 2 == 0:
                x, y, th = self.pose()
                self.theta = th
                await self.emit({"type": "pose", "x": round(x, 3), "y": round(y, 3), "theta": round(th, 1),
                                 "front": None if front is None else round(front, 3),
                                 "moving": bool(moving), "blocked": blocked, "imu_ok": True,
                                 "rssi": None if self.ema is None else round(self.ema, 1),
                                 "auto": self.auto["on"], "busy": self.busy or self.quick_busy})
            if tick % 5 == 0 and not self.busy:
                await self.emit({"type": "live", "wifi_rssi": None if self.ema is None else round(self.ema),
                                 "theta": round(self.theta, 2), "uptime": self.uptime(),
                                 "stm_ok": True, "imu_ok": True, "heap": 180000})
            if tick % 20 == 0:
                await self.emit({"type": "stm", "line": f"$HB,{self.uptime()},{int(self.theta * 1000)},1*00"})

    async def command(self, cmd):
        if cmd.get("cmd") == "drive":
            l, r = int(cmd.get("l", 0)), int(cmd.get("r", 0))
            if self.busy:
                l = r = 0
            self.cmd = (max(-80, min(80, l)), max(-80, min(80, r)))
            self.cmd_until = time.monotonic() + 0.5 if (l or r) else 0.0
        elif cmd.get("cmd") == "zero":
            self.origin = (self.pos[0], self.pos[1], self.th)
            self.mark = None
            await self.emit({"type": "stm", "line": "$OK,ZERO*00"})
        elif cmd.get("cmd") == "auto":
            was = self.auto["on"]
            self.auto = {k: cmd.get(k, self.auto[k]) for k in self.auto}
            if self.auto["on"] and not was:
                self.mark = None
        elif cmd.get("cmd") == "ping":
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
        self.cmd, self.cmd_until = (0, 0), 0.0
        for stage, pct, dt in (("stm", 5, 0.2), ("wifi", 10, 1.0), ("link", 30, 1.5),
                               ("ble", 55, 3.0), ("scan", 80, 1.4), ("stm", 92, 0.1)):
            await self.emit({"type": "progress", "seq": seq, "stage": stage, "pct": pct})
            await asyncio.sleep(dt)

        rec = self.fake_record(seq, x, y)
        rec["ts"] = cmd.get("ts", int(time.time()))
        await self.emit(rec)
        await self.emit({"type": "progress", "seq": seq, "stage": "done", "pct": 100})

    def fake_record(self, seq, x, y, n_ping=50, ble_n=(18, 30)):
        """x, y are in the rover's frame; the radio model uses the room position."""
        ox, oy, _ = self.origin
        rx, ry = x + ox, y + oy
        rssi_true = path_loss_rssi((rx, ry), AP, -36)
        rssi = [rssi_true + random.gauss(0, 1.8) for _ in range(20)]
        mean = sum(rssi) / len(rssi)
        sd = math.sqrt(sum((r - mean) ** 2 for r in rssi) / (len(rssi) - 1))
        p_loss = min(0.6, 1 / (1 + math.exp((mean + 80) / 3)) + 0.004)
        n_rx = sum(random.random() > p_loss for _ in range(n_ping))
        base = 6 + 0.25 * max(0.0, -55 - mean) ** 1.5
        rtts = [max(2.0, random.gauss(base, 2 + 0.1 * base)) for _ in range(n_rx)]
        rtt = sum(rtts) / len(rtts) if rtts else None
        jit = (math.sqrt(sum((r - rtt) ** 2 for r in rtts) / (len(rtts) - 1))
               if len(rtts) > 1 else None)
        ble_true = path_loss_rssi((rx, ry), BEACON, -59, n=2.2)
        ble_seen = ble_true > -96
        ble = [ble_true + random.gauss(0, 3.5) for _ in range(random.randint(*ble_n))]
        ble_mean = sum(ble) / len(ble)
        self.theta += random.gauss(0, 0.3)

        r2 = lambda v: None if v is None else round(v, 2)
        return {
            "type": "record", "seq": seq, "ts": int(time.time()), "x": round(x, 3), "y": round(y, 3),
            "theta": round(self.theta, 2), "wifi_rssi": round(mean, 1), "wifi_rssi_sd": r2(sd),
            "channel": 6, "bssid": "SI:MU:LA:TE:D0:01",
            "loss_pct": round((n_ping - n_rx) * 100.0 / n_ping, 1), "n_tx": n_ping, "n_rx": n_rx,
            "rtt_median": r2(sorted(rtts)[len(rtts) // 2]) if rtts else None,
            "rtt_ms": r2(rtt), "rtt_min": r2(min(rtts)) if rtts else None,
            "rtt_max": r2(max(rtts)) if rtts else None, "jitter_ms": r2(jit),
            "ble_rssi": round(ble_mean, 1) if ble_seen else None,
            "ble_rssi_sd": 3.5 if ble_seen else None, "ble_samples": len(ble) if ble_seen else 0,
            "ble_devices": random.randint(4, 14), "co_channel_aps": random.randint(1, 5),
            "stm_ok": True, "imu_ok": True, "gyro_bias": round(random.gauss(-0.4, 0.02), 3),
            "stm_temp": round(29 + random.gauss(0, 0.3), 1), "battery_v": None,
        }
