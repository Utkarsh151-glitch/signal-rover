// Signal Rover - STM32 measurement node (phase 1: hand-carried, no motors).
//
// Owns heading (MPU-6050 gyro, 200 Hz), coordinates measurement stops with the ESP32 over
// USART1 (PA9/PA10), and reports a position/heading-tagged $STM record per stop.
// Protocol: ../PROTOCOL.md. Build settings: ../../docs/FLASHING.md.
//
// LED PC13: slow blink = idle OK, fast blink = calibrating or measuring (keep still),
//           solid on = error (no MPU-6050; Wi-Fi measurements still work, theta = 0).

#include <Wire.h>
#include "node_config.h"
#include "nmea_link.h"
#include "mpu6050.h"
#include "heading.h"
#include "probe_capture.h"
#include "rover.h"

TwoWire Wire2(IMU_SDA_PIN, IMU_SCL_PIN);
Mpu6050 imu(Wire2, IMU_ADDR);
NmeaLink uplink(LINK_SERIAL);
HeadingEstimator heading;
RunningStats gyroStats, tempStats;

enum class State { Calibrating, Idle, Stop };
State state = State::Idle;

bool imuOk = false;
uint8_t imuFailStreak = 0;
uint32_t imuRetryAt = 0;
uint32_t lastSampleUs = 0;
float lastTempC = 0;
uint8_t calAttempts = 0;

uint32_t phaseStartMs = 0;     // start of calibration or stop
uint32_t lastHbMs = 0;
uint32_t dwellMs = DWELL_MS_DEFAULT;
uint32_t hbMs = HB_MS_DEFAULT;
uint32_t unknownMsgs = 0;

struct StopRequest { long seq, x, y; } stopReq;

// 200 Hz IMU tick from the 1 kHz SysTick (TIM1..TIM4 are all reserved for probe/motors/encoders).
volatile uint32_t imuTicks = 0;
uint32_t handledTicks = 0;
extern "C" void HAL_SYSTICK_Callback(void) {
  static uint8_t div = 0;
  if (++div >= 1000 / IMU_RATE_HZ) {
    div = 0;
    imuTicks++;
  }
}

uint32_t linkErrors() { return uplink.errors() + unknownMsgs; }

bool startImu() {
  i2c_bus_recover(IMU_SDA_PIN, IMU_SCL_PIN);
  Wire2.begin();
  Wire2.setClock(IMU_I2C_HZ);
  imuOk = imu.begin();
  imuFailStreak = 0;
  calAttempts = 0;
  lastSampleUs = micros();
  return imuOk;
}

void beginCalibration() {
  state = State::Calibrating;
  phaseStartMs = millis();
  gyroStats.clear();
  tempStats.clear();
}

void sampleImu() {
  if (!imuOk) return;
  ImuSample s;
  if (!imu.read(s)) {
    if (++imuFailStreak >= 10) {
      imuOk = false;
      imuRetryAt = millis() + IMU_RETRY_MS;
    }
    return;
  }
  imuFailStreak = 0;
  uint32_t now = micros();
  float dt = (now - lastSampleUs) * 1e-6f;
  lastSampleUs = now;
  if (dt > 0.05f) dt = 0.05f;   // loop stalled: don't integrate a huge step
  float wz = s.gzDps();
  lastTempC = s.tempC();
#if ROVER_ENABLED
  heading.update(wz, dt, rover_encoder_dtheta_deg(), 0.98f);
#else
  heading.update(wz, dt);
#endif
  if (state != State::Idle) {
    gyroStats.add(wz);
    tempStats.add(lastTempC);
  }
}

// New bias only if the board was really still during the window.
bool acceptBias() {
  if (gyroStats.count() < 50 || gyroStats.sd() > STILL_GYRO_SD_DPS) return false;
  heading.setBias(gyroStats.mean());
  return true;
}

void finishCalibration() {
  if (acceptBias() || ++calAttempts >= 3) {
    heading.reset(0);
    state = State::Idle;
  } else {
    beginCalibration();   // moved during calibration: try again
  }
}

void finishStop() {
  if (imuOk) acceptBias();
  float temp = tempStats.count() ? tempStats.mean() : lastTempC;
  uplink.sendf("STM,%ld,%ld,%ld,%ld,%ld,%ld,%lu,%lu,%d", stopReq.seq, stopReq.x, stopReq.y,
             lroundf(heading.thetaDeg() * 1000), lroundf(heading.bias() * 1000),
             imuOk ? lroundf(temp * 10) : 0L, (unsigned long)millis(),
             (unsigned long)linkErrors(), imuOk ? 1 : 0);
  state = State::Idle;
  lastHbMs = millis();
}

void handleConfig(const LinkMessage &m) {
  if (m.count < 3) { uplink.sendf("ERR,args"); return; }
  const char *key = m.field[1];
  long v = m.num(2, -1);
  if (!strcmp(key, "dwell_ms")) {
    if (v < 500 || v > 10000) { uplink.sendf("ERR,range"); return; }
    dwellMs = v;
  } else if (!strcmp(key, "hb_ms")) {
    if (v < 200 || v > 10000) { uplink.sendf("ERR,range"); return; }
    hbMs = v;
  } else {
    uplink.sendf("ERR,key");
    return;
  }
  uplink.sendf("OK,%s", key);
}

void handleMessage(const LinkMessage &m) {
  const char *type = m.field[0];
  if (!strcmp(type, "MEAS") && m.count >= 4) {
    if (state == State::Stop) { uplink.sendf("ERR,busy"); return; }
    stopReq = {m.num(1), m.num(2), m.num(3)};
    uplink.sendf("ACK,%ld", stopReq.seq);
    state = State::Stop;
    phaseStartMs = millis();
    gyroStats.clear();
    tempStats.clear();
  } else if (!strcmp(type, "CFG")) {
    handleConfig(m);
  } else if (!strcmp(type, "PING")) {
    uplink.sendf("PONG,%ld", m.num(1));
  } else if (!strcmp(type, "DRV") || !strcmp(type, "STOP") || !strcmp(type, "GOTO")) {
#if ROVER_ENABLED
    if (!strcmp(type, "DRV")) rover_drive(m.num(1), m.num(2), m.num(3));
    else rover_stop();
    uplink.sendf("OK,%s", type);
#else
    uplink.sendf("ERR,rover_disabled");
#endif
  } else {
    unknownMsgs++;
  }
}

void updateLed() {
  uint32_t now = millis();
  bool on;
  if (state != State::Idle) on = (now / 100) % 2;   // fast: keep still
  else if (!imuOk) on = true;                        // solid: error
  else on = (now / 500) % 2;                         // slow: idle
  digitalWrite(LED_PIN, on ? LOW : HIGH);            // active low
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  uplink.begin(LINK_BAUD);
#if ENABLE_PROBE_CAPTURE
  probe_begin();
#endif
#if ROVER_ENABLED
  rover_begin();
#endif
  if (startImu()) beginCalibration();
  else imuRetryAt = millis() + IMU_RETRY_MS;
  uplink.sendf("BOOT,%d,%d", FW_VERSION, imuOk ? 1 : 0);
}

void loop() {
  if (handledTicks != imuTicks) {
    handledTicks = imuTicks;
    sampleImu();
  }

  if (!imuOk && state != State::Stop && (int32_t)(millis() - imuRetryAt) >= 0) {
    if (startImu()) beginCalibration();
    else imuRetryAt = millis() + IMU_RETRY_MS;
  }

  LinkMessage msg;
  while (uplink.poll(msg)) handleMessage(msg);

  uint32_t now = millis();
  if (state == State::Calibrating && now - phaseStartMs >= BOOT_CAL_MS) {
    if (imuOk) finishCalibration();
    else state = State::Idle;
  }
  if (state == State::Stop && now - phaseStartMs >= dwellMs) finishStop();

  if (state != State::Stop && now - lastHbMs >= hbMs) {
    lastHbMs = now;
    uplink.sendf("HB,%lu,%ld,%d", (unsigned long)now, lroundf(heading.thetaDeg() * 1000), imuOk ? 1 : 0);
  }

#if ROVER_ENABLED
  rover_poll();
#endif
  updateLed();
}
