// Signal Rover - STM32 node: measurement stops + remote-control rover (ROVER_ENABLED, see rover.h).
//
// Owns heading (MPU-6050 gyro, 200 Hz), coordinates measurement stops with the ESP32 over
// USART1 (PA9/PA10), and reports a position/heading-tagged $STM record per stop. On the rover it
// also drives the L298N ($DRV with a dead-man timeout), stops for obstacles (front HC-SR04), tracks
// position (encoder + gyro) and streams it as $POS.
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
RunningStats tempStats;

// Yaw is the rotation about the vertical, whatever way the module is mounted:
//   yaw_rate = up . (w - b)   with up = unit gravity vector and b = gyro bias vector,
// both estimated while the node stands still (boot calibration and every stop).
// (Needed in practice: the GY-521 clone here is mounted upright and its Z gyro is dead.)
struct StillWindow {
  RunningStats g[3], a[3];
  void clear() { for (uint8_t i = 0; i < 3; i++) { g[i].clear(); a[i].clear(); } }
  void add(const Vec3 &w, const Vec3 &acc) {
    g[0].add(w.x); g[1].add(w.y); g[2].add(w.z);
    a[0].add(acc.x); a[1].add(acc.y); a[2].add(acc.z);
  }
} still;
Vec3 gyroBias;                 // dps
Vec3 upAxis = {0, 0, 1};       // unit vector, sensor frame

enum class State { Calibrating, Idle, Stop };
State state = State::Idle;

bool imuOk = false;
uint8_t imuFailStreak = 0;
uint32_t imuRetryAt = 0;
uint32_t lastSampleUs = 0;
float lastTempC = 0;
ImuSample lastSample;   // last raw IMU sample (diagnostics over SWD)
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
#if ROVER_ENABLED
  rover_tick_1ms();   // motor dead-man cut-off, independent of loop()
#endif
  static uint8_t div = 0;
  if (++div >= 1000 / IMU_RATE_HZ) {
    div = 0;
    imuTicks++;
  }
}

uint32_t linkErrors() { return uplink.errors() + unknownMsgs; }

bool startImu() {
  // No MPU board (no pull-ups) -> the I2C peripheral would block for ~100 ms per try and stutter the
  // rover's drive loop. Only probe when both lines are pulled high by a module.
  Wire2.end();
  pinMode(IMU_SDA_PIN, INPUT_PULLDOWN);
  pinMode(IMU_SCL_PIN, INPUT_PULLDOWN);
  delayMicroseconds(200);
  if (!digitalRead(IMU_SDA_PIN) || !digitalRead(IMU_SCL_PIN)) {
    pinMode(IMU_SDA_PIN, INPUT);
    pinMode(IMU_SCL_PIN, INPUT);
    imuOk = false;
    return false;
  }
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
  still.clear();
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
  Vec3 w = {s.gx / 131.0f, s.gy / 131.0f, s.gz / 131.0f};   // dps, +-250 dps range
  Vec3 acc = {s.ax / 16384.0f, s.ay / 16384.0f, s.az / 16384.0f};   // g, +-2 g range
  lastTempC = imu.tempC(s);
  lastSample = s;
  float yawRate = upAxis.dot(w - gyroBias);
  heading.update(yawRate, dt);   // gyro only: one encoder cannot measure turning
  if (state != State::Idle) {
    still.add(w, acc);
    tempStats.add(lastTempC);
  }
}

// New gravity direction + bias only if the board was really still during the window.
bool acceptBias() {
  if (still.g[0].count() < 50) return false;
  Vec3 g = {still.a[0].mean(), still.a[1].mean(), still.a[2].mean()};
  float gNorm = g.norm();
  if (gNorm < 0.7f || gNorm > 1.3f) return false;   // not ~1 g: moving, or accel not working
  Vec3 up = g.scaled(1.0f / gNorm);
  // upper bound of the yaw-rate noise from the per-axis gyro noise
  float yawSd = fabsf(up.x) * still.g[0].sd() + fabsf(up.y) * still.g[1].sd() + fabsf(up.z) * still.g[2].sd();
  if (yawSd > STILL_GYRO_SD_DPS) return false;
  upAxis = up;
  gyroBias = {still.g[0].mean(), still.g[1].mean(), still.g[2].mean()};
  return true;
}

float yawBias() { return upAxis.dot(gyroBias); }   // reported as gyro_bias (dps about the vertical)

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
             lroundf(heading.thetaDeg() * 1000), lroundf(yawBias() * 1000),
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
#if ROVER_ENABLED
    rover_stop();   // a full measurement needs the rover standing still (also re-estimates gyro bias)
#endif
    uplink.sendf("ACK,%ld", stopReq.seq);
    state = State::Stop;
    phaseStartMs = millis();
    still.clear();
    tempStats.clear();
  } else if (!strcmp(type, "CFG")) {
    handleConfig(m);
  } else if (!strcmp(type, "PING")) {
    uplink.sendf("PONG,%ld", m.num(1));
  } else if (!strcmp(type, "DRV") || !strcmp(type, "STOP") || !strcmp(type, "ZERO")) {
#if ROVER_ENABLED
    if (!strcmp(type, "DRV") && m.count >= 3) {
      // $DRV,left_pct,right_pct[,ttl_ms]: no reply (it repeats every 100 ms). Ignored while the
      // rover must stand still (boot calibration, measurement stop).
      if (state == State::Idle) rover_drive(m.num(1), m.num(2), m.num(3, 500));
      else rover_stop();
    } else if (!strcmp(type, "STOP")) {
      rover_stop();
    } else if (!strcmp(type, "ZERO")) {
      rover_zero();
      heading.reset(0);
      uplink.sendf("OK,ZERO");
    }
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
  rover_poll(heading.thetaDeg());
  static uint32_t lastPoseMs = 0;
  if (now - lastPoseMs >= POSE_MS) {
    lastPoseMs = now;
    // $POS,x_mm,y_mm,theta_mdeg,front_mm,flags  (flags: bit0 motors on, bit1 blocked, bit2 imu_ok)
    uplink.sendf("POS,%ld,%ld,%ld,%ld,%u", rover_x_mm(), rover_y_mm(), lroundf(heading.thetaDeg() * 1000),
                 rover_front_mm(), (unsigned)(rover_flags() | (imuOk ? 4 : 0)));
  }
#endif
  updateLed();
}
