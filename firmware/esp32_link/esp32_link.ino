// Signal Rover - ESP32 radio node.
//
// Measures Wi-Fi RSSI, UDP packet loss / RTT (paper eq. 12) and BLE beacon RSSI at each stop,
// merges them with the STM32's $STM heading record and sends one JSON record to the laptop
// bridge. Protocol: ../PROTOCOL.md. Settings: config.h (copy config.example.h).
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

// Measurement request handed from loop() to the task.
struct MeasureCmd { long seq; float x, y; uint32_t ts; };
QueueHandle_t measureQueue;
volatile bool measuring = false;
bool scanCoChannel = SCAN_CO_CHANNEL;

bool stmAlive() { return millis() - stmLastSeenMs < 3000; }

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

void runMeasurement(const MeasureCmd &cmd) {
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
  Serial.printf("[STM] %s\n", stm.raw());
  stmLastSeenMs = millis();
  const char *t = m.field[0];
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
    MeasureCmd m{in["seq"] | 0L, in["x"] | 0.0f, in["y"] | 0.0f, in["ts"] | 0u};
    xQueueSend(measureQueue, &m, 0);
  } else if (!strcmp(cmd, "ping")) {
    out["type"] = "pong";
    out["n"] = in["n"] | 0;
    bridgeSend(out);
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
  sendLive();
  delay(2);
}
