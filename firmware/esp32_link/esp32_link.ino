// Signal Rover - ESP32 radio node.
//
// Measures Wi-Fi RSSI, UDP packet loss / RTT (paper eq. 12) and BLE beacon RSSI at each stop,
// merges them with the STM32's $STM heading record and sends one JSON record to the laptop
// bridge. Remote-control rover: relays drive commands to the STM32 ($DRV with a dead-man ttl),
// forwards its pose, and auto-marks a quick record when the smoothed RSSI changes by a threshold.
// Protocol: ../PROTOCOL.md. Settings: config.h (copy config.example.h).
//
// Board: "ESP32 Dev Module", Partition Scheme "Huge APP (3MB No OTA/1MB SPIFFS)".
// USB serial (115200) is the debug window: every STM32 line is echoed with an [STM] prefix.

#include <WiFi.h>
#include <WiFiUdp.h>
#include <ArduinoJson.h>
#include "config.h"
#include "nmea_link.h"
#include "ble_probe.h"
#include "stats.h"
#include "router_ping.h"

#define FW_VERSION 1
#define STM_RX_PIN 16   // <- STM32 PA9
#define STM_TX_PIN 17   // -> STM32 PA10
#define BATTERY_PIN 34

#define RSSI_SAMPLES 20
#define RSSI_PERIOD_MS 50
#define LT_PACKETS 50
#define LT_PERIOD_MS 20
#define LT_TAIL_MS 500
#define LT_PAYLOAD 64
#define ACK_TIMEOUT_MS 400
#define STM_TIMEOUT_MS 5000

// Remote-control rover
#define DRIVE_TTL_MS 500        // each $DRV keeps the motors on this long; the phone repeats it every 100 ms
#define POSE_SEND_MS 200        // pose to the bridge (5 Hz)
#define RSSI_EMA_MS 100         // Wi-Fi RSSI sampling for the auto-mark trigger
#define RSSI_EMA_ALPHA 0.25f    // ~0.4 s time constant
#define QUICK_RSSI_SAMPLES 5
#define QUICK_PINGS 10          // to the AP, 20 ms apart
#define QUICK_BLE_MS 800

NmeaLink stm(Serial2);
WiFiClient bridge;
WiFiUDP discovery;
SemaphoreHandle_t bridgeMutex;    // bridge socket is written from loop() and the measure task
SemaphoreHandle_t stmTxMutex;

IPAddress bridgeIp;
bool bridgeKnown = false;
uint32_t nextConnectMs = 0;
String rxLine;

// STM32 state, written by loop(), read by the measure task.
portMUX_TYPE stmMux = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t stmLastSeenMs = 0;
volatile bool stmImuOk = false;
volatile long stmThetaMdeg = 0;
volatile long stmAckSeq = -1;
struct StmRecord {
  long seq, x, y, theta, bias, temp, uptime, linkErrs, imuOk;
};
StmRecord stmRec;
volatile bool stmRecValid = false;

// Measurement request handed from loop() to the task. quick = auto-mark while driving (no stop).
struct MeasureCmd { long seq; float x, y; uint32_t ts; bool quick; const char *trigger; };
QueueHandle_t measureQueue;
volatile bool measuring = false;
bool scanCoChannel = SCAN_CO_CHANNEL;

// Rover pose from the STM32's $POS (10 Hz).
volatile long poseXmm = 0, poseYmm = 0, poseThetaMdeg = 0, poseFrontMm = -1;
volatile uint8_t poseFlags = 0;
volatile uint32_t poseMs = 0;
bool poseSeen = false;

// Auto-mark: a quick record whenever the smoothed RSSI has changed by thrDb since the last mark
// (at least minM away), or the rover has moved maxM without a mark.
struct AutoCfg { bool on = false; float thrDb = 3, minM = 0.3f, maxM = 1.5f; } autoCfg;
float rssiEma = NAN;
bool haveMark = false;
float markX = 0, markY = 0, markRssi = 0;
long autoSeq = 0;

bool stmAlive() { return millis() - stmLastSeenMs < 3000; }
bool poseFresh() { return poseSeen && millis() - poseMs < 500; }

void bridgeSend(JsonDocument &doc) {
  String line;
  serializeJson(doc, line);
  line += '\n';
  xSemaphoreTake(bridgeMutex, portMAX_DELAY);
  // A dead bridge must never stall loop(): drop the socket on any short write and reconnect later.
  if (bridge.connected() && bridge.write((const uint8_t *)line.c_str(), line.length()) != line.length()) {
    bridge.stop();
    Serial.println("[NET] bridge write failed, reconnecting");
  }
  xSemaphoreGive(bridgeMutex);
}

void sendProgress(long seq, const char *stage, int pct) {
  JsonDocument d;
  d["type"] = "progress";
  d["seq"] = seq;
  d["stage"] = stage;
  d["pct"] = pct;
  bridgeSend(d);
}

template <typename... Args>
void stmSend(const char *fmt, Args... args) {
  xSemaphoreTake(stmTxMutex, portMAX_DELAY);
  stm.sendf(fmt, args...);
  xSemaphoreGive(stmTxMutex);
}

// ---------------------------------------------------------------- measurement task

// Paper eq. (12): loss = (Ntx - Nrx) / Ntx * 100, RTT from echoed micros() timestamps.
void linkTest(Stats &rtt, uint32_t &nrx) {
  WiFiUDP udp;
  udp.begin(5015);
  uint8_t pkt[LT_PAYLOAD];
  bool got[LT_PACKETS] = {false};
  nrx = 0;
  auto drain = [&]() {
    while (int len = udp.parsePacket()) {
      uint8_t in[LT_PAYLOAD];
      if (len != LT_PAYLOAD || udp.read(in, sizeof(in)) != LT_PAYLOAD) { udp.clear(); continue; }
      uint32_t seq, ts;
      memcpy(&seq, in + 4, 4);
      memcpy(&ts, in + 8, 4);
      if (memcmp(in, "SRLT", 4) || seq >= LT_PACKETS || got[seq]) continue;
      got[seq] = true;
      nrx++;
      rtt.add((micros() - ts) / 1000.0);
    }
  };
  uint32_t next = millis();
  for (uint32_t i = 0; i < LT_PACKETS; i++) {
    while ((int32_t)(millis() - next) < 0) { drain(); delay(1); }
    next += LT_PERIOD_MS;
    memset(pkt, 0, sizeof(pkt));
    memcpy(pkt, "SRLT", 4);
    uint32_t ts = micros();
    memcpy(pkt + 4, &i, 4);
    memcpy(pkt + 8, &ts, 4);
    udp.beginPacket(bridgeIp, BRIDGE_ECHO_PORT);
    udp.write(pkt, sizeof(pkt));
    udp.endPacket();
  }
  uint32_t tail = millis();
  while (millis() - tail < LT_TAIL_MS) { drain(); delay(2); }
  udp.stop();
}

// Auto-mark while driving: ~1.2 s, no stop. Wi-Fi RSSI, a short ping burst to the AP and a short BLE scan.
void runQuick(const MeasureCmd &cmd) {
  Stats rssi;
  for (int i = 0; i < QUICK_RSSI_SAMPLES; i++) {
    int r = WiFi.RSSI();
    if (r != 0) rssi.add(r);
    delay(20);
  }
  int channel = WiFi.channel();
  IPAddress gateway = WiFi.gatewayIP();
  PingResult ap = router_ping(gateway, QUICK_PINGS, 20, 300);
  BleResult ble = ble_scan(QUICK_BLE_MS, BLE_TARGET_NAME, BLE_TARGET_MFG, BLE_ACTIVE_SCAN);
  WiFi.setSleep(false);

  JsonDocument d;
  d["type"] = "record";
  d["auto"] = true;
  d["trigger"] = cmd.trigger;
  d["seq"] = cmd.seq;   // the bridge renumbers auto records and stamps ts
  d["ts"] = 0;
  d["x"] = cmd.x;
  d["y"] = cmd.y;
  d["theta"] = poseThetaMdeg / 1000.0;
  if (rssi.n) {
    d["wifi_rssi"] = round(rssi.mean() * 10) / 10;
    d["wifi_rssi_sd"] = round(rssi.sd() * 100) / 100;
  } else {
    d["wifi_rssi"] = nullptr;
    d["wifi_rssi_sd"] = nullptr;
  }
  d["channel"] = channel;
  d["bssid"] = WiFi.BSSIDstr();
  auto num = [&](const char *key, double v) {
    if (isnan(v)) d[key] = nullptr;
    else d[key] = round(v * 100) / 100;
  };
  d["link_target"] = "router";
  d["gateway"] = gateway.toString();
  d["loss_pct"] = ap.lossPct;
  d["n_tx"] = ap.ntx;
  d["n_rx"] = ap.nrx;
  num("rtt_ms", ap.mean);
  num("rtt_median", ap.median);
  num("rtt_min", ap.min);
  num("rtt_max", ap.max);
  num("jitter_ms", ap.jitter);
  if (ble.seen) {
    d["ble_rssi"] = round(ble.rssiMean * 10) / 10;
    d["ble_rssi_sd"] = round(ble.rssiSd * 100) / 100;
  } else {
    d["ble_rssi"] = nullptr;
    d["ble_rssi_sd"] = nullptr;
  }
  d["ble_samples"] = ble.samples;
  d["ble_devices"] = ble.devices;
  d["co_channel_aps"] = nullptr;
  d["stm_ok"] = stmAlive();
  d["imu_ok"] = (poseFlags & 4) != 0;
#if BATTERY_SENSE
  d["battery_v"] = round(analogReadMilliVolts(BATTERY_PIN) * 133.0 / 33.0 / 10) / 100;
#else
  d["battery_v"] = nullptr;
#endif
  bridgeSend(d);
  Serial.printf("[AUTO] #%ld (%s) at %.2f,%.2f rssi=%.1f AP loss=%.0f%% ble=%s\n", cmd.seq, cmd.trigger,
                cmd.x, cmd.y, rssi.mean(), ap.lossPct, ble.seen ? String(ble.rssiMean, 1).c_str() : "none");
}

void runMeasurement(const MeasureCmd &cmd) {
  if (cmd.quick) {
    runQuick(cmd);
    return;
  }
  long xmm = lroundf(cmd.x * 1000), ymm = lroundf(cmd.y * 1000);
  portENTER_CRITICAL(&stmMux);
  stmRecValid = false;
  stmAckSeq = -1;
  portEXIT_CRITICAL(&stmMux);

  sendProgress(cmd.seq, "stm", 5);
  stmSend("MEAS,%ld,%ld,%ld", cmd.seq, xmm, ymm);
  uint32_t t0 = millis();
  while (stmAckSeq != cmd.seq && millis() - t0 < ACK_TIMEOUT_MS) delay(5);
  bool acked = stmAckSeq == cmd.seq;

  sendProgress(cmd.seq, "wifi", 10);
  Stats rssi;
  for (int i = 0; i < RSSI_SAMPLES; i++) {
    int r = WiFi.RSSI();
    if (r != 0) rssi.add(r);
    delay(RSSI_PERIOD_MS);
  }
  int channel = WiFi.channel();
  String bssid = WiFi.BSSIDstr();

  sendProgress(cmd.seq, "link", 25);
  IPAddress gateway = WiFi.gatewayIP();
  PingResult ap = router_ping(gateway, LT_PACKETS, LT_PERIOD_MS, LT_TAIL_MS);   // node <-> AP only
  sendProgress(cmd.seq, "link", 40);
  Stats rtt;   // end-to-end node <-> laptop UDP echo, kept for comparison (bridge_* fields)
  uint32_t nrx = 0;
  linkTest(rtt, nrx);

  sendProgress(cmd.seq, "ble", 55);
  BleResult ble = ble_scan(BLE_SCAN_MS, BLE_TARGET_NAME, BLE_TARGET_MFG, BLE_ACTIVE_SCAN);
  WiFi.setSleep(false);   // BT is off again: back to full-power Wi-Fi

  int coChannel = -1;
  if (scanCoChannel) {
    sendProgress(cmd.seq, "scan", 80);
    int n = WiFi.scanNetworks(false, true, false, 100);
    coChannel = 0;
    for (int i = 0; i < n; i++)
      if (WiFi.channel(i) == channel && WiFi.BSSIDstr(i) != bssid) coChannel++;
    WiFi.scanDelete();
  }

  sendProgress(cmd.seq, "stm", 92);
  t0 = millis();
  while (acked && !stmRecValid && millis() - t0 < STM_TIMEOUT_MS) delay(10);
  StmRecord s;
  portENTER_CRITICAL(&stmMux);
  bool stmOk = stmRecValid && stmRec.seq == cmd.seq;
  s = stmRec;
  portEXIT_CRITICAL(&stmMux);

  JsonDocument d;
  d["type"] = "record";
  d["seq"] = cmd.seq;
  d["ts"] = cmd.ts;
  d["x"] = cmd.x;
  d["y"] = cmd.y;
  d["theta"] = stmOk ? s.theta / 1000.0 : stmThetaMdeg / 1000.0;
  if (rssi.n) {
    d["wifi_rssi"] = round(rssi.mean() * 10) / 10;
    d["wifi_rssi_sd"] = round(rssi.sd() * 100) / 100;
  } else {
    d["wifi_rssi"] = nullptr;
    d["wifi_rssi_sd"] = nullptr;
  }
  d["channel"] = channel;
  d["bssid"] = bssid;
  auto num = [&](const char *key, double v) {
    if (isnan(v)) d[key] = nullptr;
    else d[key] = round(v * 100) / 100;
  };
  // Main link metrics (eq. 12): ICMP echo to the access point.
  d["link_target"] = "router";
  d["gateway"] = gateway.toString();
  d["loss_pct"] = ap.lossPct;
  d["n_tx"] = ap.ntx;
  d["n_rx"] = ap.nrx;
  num("rtt_ms", ap.mean);
  num("rtt_median", ap.median);
  num("rtt_min", ap.min);
  num("rtt_max", ap.max);
  num("jitter_ms", ap.jitter);
  // End-to-end to the laptop bridge (includes the laptop's Wi-Fi hop and network load).
  d["bridge_loss_pct"] = (LT_PACKETS - nrx) * 100.0 / LT_PACKETS;
  num("bridge_rtt_ms", rtt.n ? rtt.mean() : NAN);
  num("bridge_jitter_ms", rtt.n ? rtt.sd() : NAN);
  if (ble.seen) {
    d["ble_rssi"] = round(ble.rssiMean * 10) / 10;
    d["ble_rssi_sd"] = round(ble.rssiSd * 100) / 100;
  } else {
    d["ble_rssi"] = nullptr;
    d["ble_rssi_sd"] = nullptr;
  }
  d["ble_samples"] = ble.samples;
  d["ble_devices"] = ble.devices;
  d["ble_names"] = ble.names;
  if (coChannel >= 0) d["co_channel_aps"] = coChannel;
  else d["co_channel_aps"] = nullptr;
  d["stm_ok"] = stmOk;
  d["imu_ok"] = stmOk ? s.imuOk == 1 : (bool)stmImuOk;
  if (stmOk) {
    d["gyro_bias"] = s.bias / 1000.0;
    d["stm_temp"] = s.temp / 10.0;
    d["stm_link_errs"] = s.linkErrs;
  }
#if BATTERY_SENSE
  d["battery_v"] = round(analogReadMilliVolts(BATTERY_PIN) * 133.0 / 33.0 / 10) / 100;
#else
  d["battery_v"] = nullptr;
#endif
  bridgeSend(d);
  sendProgress(cmd.seq, "done", 100);

  Serial.printf("[MEAS] seq=%ld rssi=%.1f AP loss=%.0f%% median=%.1fms ble=%s stm=%s\n", cmd.seq,
                rssi.mean(), ap.lossPct, ap.median,
                ble.seen ? String(ble.rssiMean, 1).c_str() : "none", stmOk ? "ok" : "MISSING");
}

void measureTask(void *) {
  MeasureCmd cmd;
  for (;;) {
    if (xQueueReceive(measureQueue, &cmd, portMAX_DELAY) == pdTRUE) {
      measuring = true;
      runMeasurement(cmd);
      measuring = false;
    }
  }
}

// ---------------------------------------------------------------- STM32 link

void handleStm(const LinkMessage &m) {
  stmLastSeenMs = millis();
  const char *t = m.field[0];
  if (!strcmp(t, "POS") && m.count >= 6) {   // 10 Hz: not echoed (too chatty), sent as "pose" at 5 Hz
    poseXmm = m.num(1);
    poseYmm = m.num(2);
    poseThetaMdeg = m.num(3);
    poseFrontMm = m.num(4);
    poseFlags = m.num(5);
    poseMs = millis();
    poseSeen = true;
    stmThetaMdeg = poseThetaMdeg;
    stmImuOk = (poseFlags & 4) != 0;
    return;
  }
  Serial.printf("[STM] %s\n", stm.raw());
  if (!strcmp(t, "HB") && m.count >= 3) {
    stmThetaMdeg = m.num(2);
    if (m.count >= 4) stmImuOk = m.num(3) == 1;
  } else if (!strcmp(t, "BOOT") && m.count >= 3) {
    stmImuOk = m.num(2) == 1;
  } else if (!strcmp(t, "ACK") && m.count >= 2) {
    stmAckSeq = m.num(1);
  } else if (!strcmp(t, "STM") && m.count >= 10) {
    portENTER_CRITICAL(&stmMux);
    stmRec = {m.num(1), m.num(2), m.num(3), m.num(4), m.num(5), m.num(6), m.num(7), m.num(8), m.num(9)};
    stmThetaMdeg = stmRec.theta;
    stmImuOk = stmRec.imuOk == 1;
    stmRecValid = true;
    portEXIT_CRITICAL(&stmMux);
  }
  JsonDocument d;
  d["type"] = "stm";
  d["line"] = stm.raw();
  bridgeSend(d);
}

// ---------------------------------------------------------------- bridge link

void handleCommand(const String &line) {
  JsonDocument in;
  if (deserializeJson(in, line)) return;
  const char *cmd = in["cmd"] | "";
  JsonDocument out;
  if (!strcmp(cmd, "measure")) {
    if (measuring || uxQueueMessagesWaiting(measureQueue)) {
      out["type"] = "error";
      out["msg"] = "busy: a measurement is already running";
      bridgeSend(out);
      return;
    }
    MeasureCmd m{in["seq"] | 0L, in["x"] | 0.0f, in["y"] | 0.0f, in["ts"] | 0u, false, "manual"};
    xQueueSend(measureQueue, &m, 0);
  } else if (!strcmp(cmd, "ping")) {
    out["type"] = "pong";
    out["n"] = in["n"] | 0;
    bridgeSend(out);
  } else if (!strcmp(cmd, "drive")) {
    int l = constrain((int)(in["l"] | 0), -100, 100), r = constrain((int)(in["r"] | 0), -100, 100);
    if (!l && !r) stmSend("STOP");
    else stmSend("DRV,%d,%d,%d", l, r, DRIVE_TTL_MS);
  } else if (!strcmp(cmd, "zero")) {
    stmSend("ZERO");
    haveMark = false;
  } else if (!strcmp(cmd, "auto")) {
    bool was = autoCfg.on;
    autoCfg.on = in["on"] | false;
    autoCfg.thrDb = constrain((float)(in["thr"] | 3.0f), 0.5f, 20.0f);
    autoCfg.minM = constrain((float)(in["min"] | 0.3f), 0.05f, 5.0f);
    autoCfg.maxM = constrain((float)(in["max"] | 1.5f), autoCfg.minM, 10.0f);
    if (autoCfg.on && !was) haveMark = false;   // first mark right where auto-mark is switched on
  } else if (!strcmp(cmd, "config")) {
    const char *key = in["key"] | "";
    long value = in["value"] | 0L;
    if (!strcmp(key, "scan_aps")) scanCoChannel = value != 0;
    else stmSend("CFG,%s,%ld", key, value);
  }
}

void sendHello() {
  JsonDocument d;
  d["type"] = "hello";
  d["fw"] = FW_VERSION;
  d["ip"] = WiFi.localIP().toString();
  d["mac"] = WiFi.macAddress();
  d["ssid"] = WiFi.SSID();
  d["stm_ok"] = stmAlive();
  d["imu_ok"] = (bool)stmImuOk;
  d["ble_target"] = BLE_TARGET_NAME;
  bridgeSend(d);
}

void serviceBridge() {
  // discovery broadcasts: "SIGROVER_BRIDGE,<tcp>,<udp>"
  if (int len = discovery.parsePacket()) {
    char buf[48] = {0};
    discovery.read(buf, min(len, (int)sizeof(buf) - 1));
    if (!strncmp(buf, "SIGROVER_BRIDGE", 15) && strlen(BRIDGE_HOST) == 0) {
      IPAddress ip = discovery.remoteIP();
      if (!bridgeKnown || (ip != bridgeIp && !bridge.connected())) {
        bridgeIp = ip;
        bridgeKnown = true;
        nextConnectMs = 0;
        Serial.printf("[NET] bridge discovered at %s\n", ip.toString().c_str());
      }
    }
  }

  static bool wasConnected = false;
  if (wasConnected && !bridge.connected()) stmSend("STOP");   // lost the phone/laptop link: stop at once
  wasConnected = bridge.connected();
  if (!bridge.connected()) {
    if (bridgeKnown && WiFi.isConnected() && (int32_t)(millis() - nextConnectMs) >= 0) {
      nextConnectMs = millis() + 3000;
      xSemaphoreTake(bridgeMutex, portMAX_DELAY);
      bool ok = bridge.connect(bridgeIp, BRIDGE_TCP_PORT, 400);
      if (ok) bridge.setNoDelay(true);
      xSemaphoreGive(bridgeMutex);
      if (ok) {
        Serial.printf("[NET] connected to bridge %s:%d\n", bridgeIp.toString().c_str(), BRIDGE_TCP_PORT);
        rxLine = "";
        sendHello();
      }
    }
    return;
  }

  while (bridge.available()) {
    char c = bridge.read();
    if (c == '\n') {
      handleCommand(rxLine);
      rxLine = "";
    } else if (rxLine.length() < 512) {
      rxLine += c;
    }
  }
}

void sendLive() {
  static uint32_t last = 0;
  if (measuring || millis() - last < 500) return;
  last = millis();
  JsonDocument d;
  d["type"] = "live";
  if (WiFi.isConnected()) d["wifi_rssi"] = WiFi.RSSI();
  else d["wifi_rssi"] = nullptr;
  d["theta"] = stmThetaMdeg / 1000.0;
  d["uptime"] = millis();
  d["stm_ok"] = stmAlive();
  d["imu_ok"] = (bool)stmImuOk;
  d["heap"] = ESP.getFreeHeap();
  bridgeSend(d);
}

void serviceAuto() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if (now - last < RSSI_EMA_MS) return;
  last = now;
  if (!WiFi.isConnected()) return;
  int r = WiFi.RSSI();
  if (r == 0) return;
  rssiEma = isnan(rssiEma) ? r : rssiEma + RSSI_EMA_ALPHA * (r - rssiEma);
  if (!autoCfg.on || measuring || uxQueueMessagesWaiting(measureQueue) || !poseFresh()) return;
  float x = poseXmm / 1000.0f, y = poseYmm / 1000.0f;
  const char *why = nullptr;
  if (!haveMark) {
    why = "first";
  } else {
    float dist = hypotf(x - markX, y - markY);
    if (dist >= autoCfg.maxM) why = "distance";
    else if (dist >= autoCfg.minM && fabsf(rssiEma - markRssi) >= autoCfg.thrDb) why = "rssi";
  }
  if (!why) return;
  haveMark = true;
  markX = x;
  markY = y;
  markRssi = rssiEma;
  MeasureCmd m{++autoSeq, x, y, 0, true, why};
  xQueueSend(measureQueue, &m, 0);
}

void sendPose() {
  static uint32_t last = 0;
  if (!poseFresh() || millis() - last < POSE_SEND_MS) return;
  last = millis();
  JsonDocument d;
  d["type"] = "pose";
  d["x"] = poseXmm / 1000.0;
  d["y"] = poseYmm / 1000.0;
  d["theta"] = poseThetaMdeg / 1000.0;
  if (poseFrontMm >= 0) d["front"] = poseFrontMm / 1000.0;
  else d["front"] = nullptr;
  d["moving"] = (poseFlags & 1) != 0;
  d["blocked"] = (poseFlags & 2) != 0;
  d["imu_ok"] = (poseFlags & 4) != 0;
  if (isnan(rssiEma)) d["rssi"] = nullptr;
  else d["rssi"] = round(rssiEma * 10) / 10;
  d["auto"] = autoCfg.on;
  d["busy"] = (bool)measuring;
  bridgeSend(d);
}

// ---------------------------------------------------------------- setup / loop

void onWifiEvent(WiFiEvent_t event) {
  if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP)
    Serial.printf("[NET] Wi-Fi '%s' connected, IP %s, RSSI %d dBm, channel %d\n", WIFI_SSID,
                  WiFi.localIP().toString().c_str(), WiFi.RSSI(), WiFi.channel());
  else if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED)
    Serial.println("[NET] Wi-Fi disconnected, retrying");
}

void setup() {
  Serial.begin(115200);
  Serial2.begin(115200, SERIAL_8N1, STM_RX_PIN, STM_TX_PIN);
  delay(200);
  Serial.printf("\n[BOOT] Signal Rover ESP32 link fw %d\n", FW_VERSION);

  bridgeMutex = xSemaphoreCreateMutex();
  stmTxMutex = xSemaphoreCreateMutex();
  measureQueue = xQueueCreate(1, sizeof(MeasureCmd));

  WiFi.onEvent(onWifiEvent);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);   // no modem sleep: RTT/loss must reflect the link, not power save
  if (strlen(WIFI_PASS)) WiFi.begin(WIFI_SSID, WIFI_PASS);
  else WiFi.begin(WIFI_SSID);   // open network, e.g. a phone hotspot without a password
  Serial.printf("[NET] joining '%s' ...\n", WIFI_SSID);

  if (strlen(BRIDGE_HOST)) {
    bridgeKnown = bridgeIp.fromString(BRIDGE_HOST);
    if (!bridgeKnown) Serial.println("[NET] BRIDGE_HOST must be an IP address; using discovery");
  }
  discovery.begin(DISCOVERY_PORT);

  ble_begin();
  xTaskCreatePinnedToCore(measureTask, "measure", 8192, nullptr, 1, nullptr, 1);
  enableLoopWDT();   // loop() stuck > 5 s (network stall) -> reboot and reconnect instead of hanging
}

void loop() {
  LinkMessage msg;
  while (stm.poll(msg)) handleStm(msg);
  serviceBridge();
  serviceAuto();
  sendPose();
  sendLive();
  delay(2);
}
