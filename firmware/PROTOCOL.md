# Signal Rover protocols

Three links:

```
 STM32 (stm32_node) ──UART 115200 8N1──> ESP32 (esp32_link) ──Wi-Fi TCP 5006 / UDP 5005──> laptop bridge ──WebSocket /ws──> browser
   PA9  TX  ───────────────────────────>  GPIO16 RX2
   PA10 RX  <───────────────────────────  GPIO17 TX2
   GND ───────────────────────────────── GND
```

## 1. STM32 ↔ ESP32 (UART, NMEA-style ASCII)

Every message is one line:

```
$TYPE,field1,field2,...*CS\n
```

- `CS` = XOR of every byte **between** `$` and `*` (not including them), written as 2 upper-case hex digits.
- Lines end with `\n` (a preceding `\r` is ignored). Max line length 96 bytes.
- A receiver **drops** any line with a missing/bad checksum or unknown type and increments its
  `link_errs` counter. It never answers a bad line.
- All numbers are integers (fixed-point), no floats on the wire.

Example: `$HB,15230,-1250,1*` + checksum → `$HB,15230,-1250,1*09` (see `nmea_checksum()` in both sketches).

### ESP32 → STM32

| Message | Meaning |
|---|---|
| `$MEAS,seq,x_mm,y_mm` | Start a measurement stop at (x, y). Phase 1: position comes from the dashboard click. |
| `$CFG,key,value` | Change a setting. Keys: `dwell_ms` (500–10000, default 1500), `hb_ms` (200–10000, default 1000). |
| `$PING,n` | Link test; STM32 answers `$PONG,n`. |

### STM32 → ESP32

| Message | Meaning |
|---|---|
| `$BOOT,fw,imu_ok` | Sent once after reset. `fw` = firmware version number, `imu_ok` = 1 if the MPU-6050 answered `WHO_AM_I`. |
| `$ACK,seq` | Sent immediately after a valid `$MEAS`. |
| `$STM,seq,x_mm,y_mm,theta_mdeg,gyro_bias_mdps,temp_c10,uptime_ms,link_errs,imu_ok` | End of the dwell window (default 1.5 s): heading θ in milli-degrees, re-estimated gyro-Z bias in milli-deg/s, MPU die temperature in 0.1 °C, `link_errs` = bad lines received since boot. |
| `$HB,uptime_ms,theta_mdeg,imu_ok` | Heartbeat every `hb_ms` (1 s) while idle (also while calibrating). |
| `$OK,key` / `$ERR,reason` | Answer to `$CFG` (reasons: `key`, `range`, `busy`). |
| `$PONG,n` | Answer to `$PING`. |

### During a stop

1. ESP32 sends `$MEAS`. STM32 answers `$ACK` at once, then switches the LED to fast blink.
2. For `dwell_ms` the STM32 keeps integrating the gyro and also averages ω_z. The rover is standing
   still, so that average is the new bias estimate b̂g (used from then on). The heading itself is not
   reset.
3. STM32 sends `$STM` with the same `seq`. While the stop runs, a new `$MEAS` is answered with `$ERR,busy`.
4. ESP32 runs its Wi-Fi / link / BLE tests in parallel with the dwell, then waits for `$STM`
   (timeout 5 s → `stm_ok=false` in the record).

### Reserved for the rover phase (not implemented yet)

`$DRV,left_pct,right_pct,ms` · `$STOP` · `$GOTO,x_mm,y_mm` · `$POSE,x_mm,y_mm,theta_mdeg,v_mmps` ·
`$RNG,front_mm,left_mm,right_mm`

## 2. ESP32 ↔ laptop bridge (Wi-Fi)

### Bridge discovery (UDP 5007)

The bridge broadcasts `SIGROVER_BRIDGE,<tcp_port>,<udp_echo_port>` to `255.255.255.255:5007` once per
second. If `BRIDGE_HOST` in `config.h` is empty, the ESP32 listens on 5007 and connects to the sender's
IP. (A phone hotspot gives the laptop a different IP every time, so this avoids editing `config.h`.)

### TCP 5006: JSON lines (one JSON object per `\n`)

ESP32 → bridge:

```json
{"type":"hello","fw":1,"ip":"10.127.158.40","mac":"…","ssid":"Adil","stm_ok":true}
{"type":"live","wifi_rssi":-58,"theta":12.5,"uptime":123456,"stm_ok":true,"imu_ok":true,"heap":180000}
{"type":"progress","seq":7,"stage":"wifi"|"link"|"ble"|"scan"|"stm"|"done","pct":40}
{"type":"record","seq":7,"ts":1730620000,"x":2.4,"y":1.8,"theta":12.5,
 "wifi_rssi":-61.4,"wifi_rssi_sd":1.9,"channel":6,"bssid":"AA:BB:…",
 "loss_pct":2.0,"rtt_ms":18.3,"rtt_min":9.1,"rtt_max":61.0,"jitter_ms":7.4,
 "ble_rssi":-71.2,"ble_rssi_sd":3.1,"ble_samples":24,"ble_devices":9,
 "co_channel_aps":3,"stm_ok":true,"imu_ok":true,"battery_v":null,"gyro_bias":-0.41,"stm_temp":29.1}
{"type":"stm","line":"$HB,15230,-1250,1*09"}          (raw STM32 lines, for the debug console)
{"type":"pong","n":1}
{"type":"error","msg":"…"}
```

Units: x, y in metres; θ in degrees; RSSI in dBm; RTT / jitter in ms; `ts` = Unix seconds from the
bridge clock (the ESP32 copies it from the `measure` command). `ble_rssi` is `null` when the beacon
was not seen.

Bridge → ESP32:

```json
{"cmd":"measure","seq":7,"x":2.4,"y":1.8,"ts":1730620000}
{"cmd":"config","key":"dwell_ms","value":1500}
{"cmd":"ping","n":1}
```

### UDP 5005: link test (paper eq. 12)

ESP32 sends `Ntx = 50` datagrams of 64 bytes, 20 ms apart, to `bridge:5005`. Payload: bytes 0–3 `"SRLT"`,
4–7 `seq` (u32 LE), 8–11 `micros()` timestamp (u32 LE), the rest zero. The bridge echoes each datagram
unchanged. The ESP32 counts echoes that arrive up to 500 ms after the last send:

```
loss_pct = (Ntx − Nrx) / Ntx × 100
rtt      = micros_now − echoed_timestamp   → mean, min, max, jitter (= standard deviation)
```

## 3. Bridge ↔ browser (WebSocket `/ws`, JSON)

Bridge → browser: `{"type":"status","bridge":true,"esp":bool,"stm":bool,"esp_ip":…,"session":…}`,
plus every `live`, `progress`, `record`, `stm` message from the ESP32 unchanged, and
`{"type":"session","name":…,"records":[…]}` when a browser connects.

Browser → bridge: `{"cmd":"measure","x":2.4,"y":1.8}`, `{"cmd":"config",…}`, `{"cmd":"ping"}`,
`{"cmd":"new_session"}`. The bridge adds `seq` and `ts` before forwarding to the ESP32.

HTTP: `GET /` → dashboard, `GET /api/sessions` → list, `GET /api/sessions/<name>` → records of one
saved session (from `data/sessions/<name>.jsonl`).
