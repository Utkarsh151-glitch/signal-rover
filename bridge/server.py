"""Signal Rover laptop bridge.

    python bridge/server.py              # real ESP32
    python bridge/server.py --simulate   # fake ESP32, no hardware needed

- http://localhost:8000          dashboard (static files from ../dashboard)
- http://localhost:8000/rover    phone page: drive the rover, auto-mark settings, live map
- ws://localhost:8000/ws         browser <-> bridge (JSON)
- GET /api/sessions[/<name>]     saved sessions
- TCP 5006                       ESP32 link (JSON lines)
- UDP 5005                       link-test echo (paper eq. 12)
- UDP 5007 broadcast             "SIGROVER_BRIDGE,5006,5005" so the ESP32 can find this laptop

Protocol: ../firmware/PROTOCOL.md
"""
import argparse
import asyncio
import csv
import json
import logging
import socket
import time
from datetime import datetime
from pathlib import Path

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboard"
SESSIONS = ROOT / "data" / "sessions"

HTTP_PORT = 8000
TCP_PORT = 5006
ECHO_PORT = 5005
DISCOVERY_PORT = 5007

CSV_FIELDS = ["seq", "ts", "x", "y", "theta", "wifi_rssi", "wifi_rssi_sd", "channel", "bssid",
              "link_target", "gateway", "loss_pct", "n_tx", "n_rx", "rtt_ms", "rtt_median", "rtt_min",
              "rtt_max", "jitter_ms", "bridge_loss_pct", "bridge_rtt_ms", "bridge_jitter_ms",
              "ble_rssi", "ble_rssi_sd", "ble_samples", "ble_devices", "co_channel_aps",
              "stm_ok", "imu_ok", "gyro_bias", "stm_temp", "battery_v", "data_type", "auto", "trigger"]

log = logging.getLogger("bridge")


def local_ipv4s():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except socket.gaierror:
        pass
    try:  # the address used for the default route
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


class Session:
    def __init__(self, name=None):
        SESSIONS.mkdir(parents=True, exist_ok=True)
        self.name = name or datetime.now().strftime("%Y%m%d-%H%M%S")
        self.records = []
        if name and self.jsonl.exists():   # continue a saved session (new points are appended to it)
            with self.jsonl.open(encoding="utf-8") as f:
                self.records = [json.loads(line) for line in f if line.strip()]

    @property
    def jsonl(self):
        return SESSIONS / f"{self.name}.jsonl"

    @property
    def csv(self):
        return SESSIONS / f"{self.name}.csv"

    def add(self, record):
        self.records.append(record)
        with self.jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        new = not self.csv.exists()
        with self.csv.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow({**record, "data_type": record.get("data_type", "measured")})


class Bridge:
    def __init__(self, simulate=False):
        self.simulate = simulate
        self.browsers = set()
        self.esp_writer = None
        self.esp_info = {}
        self.stm_ok = False
        self.last_live = {}
        self.seq = 0
        self.session = Session()
        self.beacon = None
        self.auto_cfg = {"cmd": "auto", "on": False, "thr": 3.0, "min": 0.3, "max": 1.5}
        self.driver = None   # browser that sent the last non-zero drive command

    # ---------------------------------------------------------------- browser side
    def status(self):
        return {"type": "status", "bridge": True, "esp": self.esp_writer is not None,
                "stm": self.stm_ok, "esp_ip": self.esp_info.get("ip"),
                "ssid": self.esp_info.get("ssid"), "session": self.session.name,
                "simulated": self.simulate, "laptop_ips": local_ipv4s(),
                "beacon": self.beacon.status() if self.beacon else "off"}

    async def broadcast(self, msg):
        data = json.dumps(msg)
        for ws in list(self.browsers):
            try:
                await ws.send_str(data)
            except ConnectionError:
                self.browsers.discard(ws)

    async def ws_handler(self, request):
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.browsers.add(ws)
        await ws.send_str(json.dumps(self.status()))
        await ws.send_str(json.dumps({"type": "session", "name": self.session.name,
                                      "records": self.session.records, "live": True}))
        await ws.send_str(json.dumps({**self.auto_cfg, "type": "auto"}))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        await self.from_browser(json.loads(msg.data), ws)
                    except (ValueError, TypeError) as e:
                        await ws.send_str(json.dumps({"type": "error", "msg": f"bad command: {e}"}))
        finally:
            self.browsers.discard(ws)
            if self.driver is ws:   # the phone that was driving went away: stop now, not after the ttl
                self.driver = None
                await self.to_esp({"cmd": "drive", "l": 0, "r": 0})
        return ws

    async def from_browser(self, cmd, ws=None):
        kind = cmd.get("cmd")
        if kind == "drive":
            clamp = lambda v: max(-100, min(100, int(v)))
            out = {"cmd": "drive", "l": clamp(cmd.get("l", 0)), "r": clamp(cmd.get("r", 0))}
            self.driver = ws if (out["l"] or out["r"]) else None
            await self.to_esp(out)
            return
        if kind == "zero":
            await self.to_esp({"cmd": "zero"})
            return
        if kind == "auto":
            self.auto_cfg = {"cmd": "auto", "on": bool(cmd.get("on")),
                             "thr": float(cmd.get("thr", 3.0)), "min": float(cmd.get("min", 0.3)),
                             "max": float(cmd.get("max", 1.5))}
            await self.to_esp(self.auto_cfg)
            await self.broadcast({**self.auto_cfg, "type": "auto"})
            log.info("auto-mark %s: %.1f dB, %.2f-%.2f m", "ON" if self.auto_cfg["on"] else "off",
                     self.auto_cfg["thr"], self.auto_cfg["min"], self.auto_cfg["max"])
            return
        if kind == "measure":
            self.seq += 1
            out = {"cmd": "measure", "seq": self.seq, "x": round(float(cmd["x"]), 3),
                   "y": round(float(cmd["y"]), 3), "ts": int(time.time())}
            if not await self.to_esp(out):
                await self.broadcast({"type": "error", "msg": "ESP32 is not connected"})
        elif kind in ("config", "ping"):
            await self.to_esp(cmd)
        elif kind == "new_session":
            self.session = Session()
            await self.broadcast({"type": "session", "name": self.session.name, "records": [],
                                  "live": True})
            await self.broadcast(self.status())
            log.info("new session %s", self.session.name)

    # ---------------------------------------------------------------- ESP32 side
    async def to_esp(self, msg):
        if self.simulate:
            asyncio.get_running_loop().create_task(self.sim.command(msg))
            return True
        if not self.esp_writer:
            return False
        self.esp_writer.write((json.dumps(msg) + "\n").encode())
        await self.esp_writer.drain()
        return True

    async def from_esp(self, msg):
        kind = msg.get("type")
        if kind == "hello":
            self.esp_info = msg
            self.stm_ok = bool(msg.get("stm_ok"))
            log.info("ESP32 hello: ip=%s ssid=%s fw=%s", msg.get("ip"), msg.get("ssid"), msg.get("fw"))
            await self.broadcast(self.status())
            await self.to_esp(self.auto_cfg)   # an ESP32 reboot forgets the auto-mark settings
            return
        if kind == "pose":
            self.last_pose = msg
            await self.broadcast(msg)
            return
        if kind == "live":
            self.last_live = msg
            if bool(msg.get("stm_ok")) != self.stm_ok:
                self.stm_ok = bool(msg.get("stm_ok"))
                await self.broadcast(self.status())
        elif kind == "record":
            msg["data_type"] = "simulated" if self.simulate else "measured"
            if msg.get("auto"):   # auto-marks are numbered by the ESP32: give them bridge seq + time
                self.seq += 1
                msg["seq"] = self.seq
                msg["ts"] = int(time.time())
            self.session.add(msg)
            log.info("record #%s at (%.2f, %.2f): wifi %s dBm, AP loss %s %%, AP rtt median %s ms, ble %s dBm",
                     msg.get("seq"), msg.get("x", 0), msg.get("y", 0), msg.get("wifi_rssi"),
                     msg.get("loss_pct"), msg.get("rtt_median", msg.get("rtt_ms")), msg.get("ble_rssi"))
        elif kind == "stm":
            if not self.stm_ok:
                self.stm_ok = True
                await self.broadcast(self.status())
        elif kind == "error":
            log.warning("ESP32: %s", msg.get("msg"))
        await self.broadcast(msg)

    async def esp_connection(self, reader, writer):
        peer = writer.get_extra_info("peername")
        if self.esp_writer:  # newest connection wins (ESP32 rebooted)
            self.esp_writer.close()
        self.esp_writer = writer
        log.info("ESP32 connected from %s:%s", *peer[:2])
        await self.broadcast(self.status())
        try:
            while line := await reader.readline():
                try:
                    await self.from_esp(json.loads(line))
                except ValueError:
                    log.warning("bad line from ESP32: %r", line[:120])
        except ConnectionError:
            pass
        finally:
            if self.esp_writer is writer:
                self.esp_writer = None
                self.stm_ok = False
                log.info("ESP32 disconnected")
                await self.broadcast(self.status())
            writer.close()

    # ---------------------------------------------------------------- HTTP API
    async def api_sessions(self, request):
        items = []
        for p in sorted(SESSIONS.glob("*.jsonl"), reverse=True):
            with p.open(encoding="utf-8") as f:
                count = sum(1 for line in f if line.strip())
            items.append({"name": p.stem, "records": count, "current": p.stem == self.session.name})
        if not any(i["current"] for i in items):
            items.insert(0, {"name": self.session.name, "records": 0, "current": True})
        return web.json_response(items)

    async def api_session(self, request):
        name = request.match_info["name"]
        if "/" in name or "\\" in name or ".." in name:
            raise web.HTTPBadRequest()
        path = SESSIONS / f"{name}.jsonl"
        if name == self.session.name:
            return web.json_response({"name": name, "records": self.session.records})
        if not path.exists():
            raise web.HTTPNotFound()
        with path.open(encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
        return web.json_response({"name": name, "records": records})


class EchoProtocol(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        if data[:4] == b"SRLT":
            self.transport.sendto(data, addr)


async def announce():
    """Broadcast our presence on every IPv4 interface (VirtualBox etc. would eat a plain broadcast)."""
    payload = f"SIGROVER_BRIDGE,{TCP_PORT},{ECHO_PORT}".encode()
    while True:
        for ip in local_ipv4s():
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((ip, 0))
                    s.sendto(payload, ("255.255.255.255", DISCOVERY_PORT))
            except OSError:
                pass
        await asyncio.sleep(1)


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--simulate", action="store_true", help="fake ESP32 + STM32 (no hardware)")
    ap.add_argument("--port", type=int, default=HTTP_PORT)
    ap.add_argument("--no-beacon", action="store_true", help="do not advertise the laptop as the BLE beacon")
    ap.add_argument("--session", metavar="NAME", help="continue a saved session, e.g. 20261110-235022")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    bridge = Bridge(simulate=args.simulate)
    if args.session:
        if not (SESSIONS / f"{args.session}.jsonl").exists():
            raise SystemExit(f"no saved session {args.session} in {SESSIONS}")
        bridge.session = Session(args.session)
        bridge.seq = max((int(r.get("seq") or 0) for r in bridge.session.records), default=0)

    @web.middleware
    async def no_cache(request, handler):   # phones otherwise keep stale app.js / styles.css
        response = await handler(request)
        response.headers["Cache-Control"] = "no-cache"
        return response

    app = web.Application(middlewares=[no_cache])
    app.router.add_get("/ws", bridge.ws_handler)
    app.router.add_get("/api/sessions", bridge.api_sessions)
    app.router.add_get("/api/sessions/{name}", bridge.api_session)
    app.router.add_get("/", lambda r: web.FileResponse(DASHBOARD / "index.html"))
    app.router.add_get("/rover", lambda r: web.FileResponse(DASHBOARD / "rover.html"))
    app.router.add_static("/", DASHBOARD)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", args.port).start()

    loop = asyncio.get_running_loop()
    if args.simulate:
        from simulator import Simulator
        bridge.sim = Simulator(bridge.from_esp)
        bridge.esp_writer = object()  # marks the (fake) ESP32 as connected
        loop.create_task(bridge.sim.run())
    else:
        await asyncio.start_server(bridge.esp_connection, "0.0.0.0", TCP_PORT)
        await loop.create_datagram_endpoint(EchoProtocol, local_addr=("0.0.0.0", ECHO_PORT))
        loop.create_task(announce())
        if not args.no_beacon:
            from ble_beacon import LaptopBeacon, TAG
            bridge.beacon = LaptopBeacon()
            if bridge.beacon.start():
                await asyncio.sleep(0.5)
                print(f" BLE beacon: laptop advertising manufacturer tag {TAG.decode()} ({bridge.beacon.status()})")

    ips = local_ipv4s()
    print("=" * 64)
    print(f" Dashboard:  http://localhost:{args.port}    Rover control (phone): http://<laptop IP>:{args.port}/rover")
    print(f" Laptop IPs: {', '.join(ips) or '(none)'}")
    if args.simulate:
        print(" Mode:       SIMULATED ESP32 (no hardware)")
    else:
        print(f" ESP32 link: TCP {TCP_PORT}, UDP echo {ECHO_PORT}, discovery broadcast UDP {DISCOVERY_PORT}")
        print(" If the ESP32 never connects or loss is 100 %: allow Python through Windows Firewall")
        print(" (Private network), or run tools/allow_firewall.ps1 once as administrator.")
    print(f" Session:    data/sessions/{bridge.session.name}.jsonl / .csv")
    print("=" * 64)
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
