// Signal Rover - hardware test for the rover build (rover phase, step 1).
//
// Checks every connection one at a time: MPU (I2C2), LM393 encoder, front + back HC-SR04,
// ESP32 UART link, and the L298N motors. Results live in the global struct `hw` (read over SWD)
// and are also sent to the ESP32 as "$TST,..." lines (visible in the bridge live feed).
//
// MOTORS STAY OFF unless the debugger writes a command: set hw.cmd_left / hw.cmd_right (percent,
// clamped to +-MAX_PCT) and hw.cmd_ms (clamped to MAX_MS), then increment hw.cmd_seq.
// The run stops by itself after cmd_ms.

#include <Wire.h>
#include <stdarg.h>

#define LED_PIN PC13
// L298N: channel A = left motors (OUT1/OUT2), channel B = right motors (OUT3/OUT4)
#define M_ENA PA0
#define M_IN1 PB0
#define M_IN2 PB1
#define M_ENB PA1
#define M_IN3 PB8
#define M_IN4 PB9
#define ENC_PIN PA6
#define US_F_TRIG PA2
#define US_F_ECHO PB7   // 5 V-tolerant
#define US_B_TRIG PB5
#define US_B_ECHO PA8   // 5 V-tolerant
#define I2C_SDA PB11
#define I2C_SCL PB10

#define MAX_PCT 70
#define MAX_MS 8000   // long enough to measure with a multimeter (wheels in the air)
#define ECHO_TIMEOUT_US 70000UL   // > 38 ms "no object" pulse; 0 = no pulse at all (wiring)

struct HwTest {
  uint32_t magic;          // 0x52565431 'RVT1'
  uint32_t uptime_ms;
  uint32_t loops;
  uint32_t i2c_idle;       // bit0 = SDA high, bit1 = SCL high with internal pull-DOWN (=> module pull-ups present)
  uint32_t i2c_count;      // devices answering in the last scan
  uint32_t i2c_addrs;      // first 4 addresses, byte-packed
  uint32_t who;            // WHO_AM_I, 0xFF = no answer
  uint32_t imu_ok;
  int32_t ax, ay, az, gx, gy, gz, temp;
  uint32_t imu_reads, imu_errs;
  uint32_t enc_edges;
  uint32_t enc_level;
  uint32_t front_us, back_us;   // last echo width, 0 = timeout
  uint32_t front_ok, front_to, back_ok, back_to;
  uint32_t rx_bytes, rx_lines;
  uint32_t cmd_seq;        // written by the debugger
  int32_t cmd_left, cmd_right;
  uint32_t cmd_ms;
  uint32_t done_seq;
  uint32_t motor_on;
  uint32_t enc_last_run;   // encoder edges counted during the last motor run
  char last_rx[64];
};
HwTest hw __attribute__((used));

TwoWire Wire2(I2C_SDA, I2C_SCL);
volatile uint32_t encEdges = 0;
uint8_t imuAddr = 0;
uint32_t encAtStart = 0;

// Motor cut-off runs in the 1 kHz SysTick interrupt, so it fires on time even if loop() stalls.
volatile uint32_t motorStopAt = 0;
volatile bool motorArmed = false;
extern "C" void HAL_SYSTICK_Callback(void) {
  if (motorArmed && (int32_t)(HAL_GetTick() - motorStopAt) >= 0) {
    TIM2->CCR1 = 0;   // ENA (PA0) duty 0
    TIM2->CCR2 = 0;   // ENB (PA1) duty 0
    GPIOB->BRR = (1u << 0) | (1u << 1) | (1u << 8) | (1u << 9);   // IN1..IN4 low
    motorArmed = false;
  }
}
uint32_t nextPing = 0, nextImu = 0, nextTst = 0, nextHb = 0, nextScan = 0;
bool pingFront = true;
char rxBuf[64];
uint8_t rxLen = 0;

void encIsr() { encEdges++; }

// ---------------------------------------------------------------- link
void sendLine(const char *fmt, ...) {
  char body[90];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(body, sizeof body, fmt, ap);
  va_end(ap);
  uint8_t cs = 0;
  for (const char *p = body; *p; p++) cs ^= (uint8_t)*p;
  char out[100];
  snprintf(out, sizeof out, "$%s*%02X\n", body, cs);
  Serial1.print(out);
}

void pollRx() {
  while (Serial1.available()) {
    char c = Serial1.read();
    hw.rx_bytes++;
    if (c == '\r') continue;
    if (c == '\n') {
      rxBuf[rxLen] = 0;
      memcpy(hw.last_rx, rxBuf, rxLen + 1);
      hw.rx_lines++;
      if (!strncmp(rxBuf, "$CFG,", 5)) sendLine("OK,cfg_rx_%lu", (unsigned long)hw.rx_lines);
      else if (!strncmp(rxBuf, "$PING,", 6)) sendLine("PONG,%ld", atol(rxBuf + 6));
      rxLen = 0;
    } else if (rxLen < sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = c;
    }
  }
}

// ---------------------------------------------------------------- motors
void setSide(uint32_t en, uint32_t a, uint32_t b, int pct) {
  if (pct > MAX_PCT) pct = MAX_PCT;
  if (pct < -MAX_PCT) pct = -MAX_PCT;
  digitalWrite(a, pct > 0 ? HIGH : LOW);
  digitalWrite(b, pct < 0 ? HIGH : LOW);
  analogWrite(en, (abs(pct) * 255) / 100);
}

void motorsOff() {
  setSide(M_ENA, M_IN1, M_IN2, 0);
  setSide(M_ENB, M_IN3, M_IN4, 0);
  if (hw.motor_on) hw.enc_last_run = encEdges - encAtStart;
  hw.motor_on = 0;
}

void pollMotorCmd() {
  uint32_t seq = *(volatile uint32_t *)&hw.cmd_seq;
  if (seq != hw.done_seq) {
    hw.done_seq = seq;
    uint32_t ms = *(volatile uint32_t *)&hw.cmd_ms;
    if (ms > MAX_MS) ms = MAX_MS;
    encAtStart = encEdges;
    motorStopAt = HAL_GetTick() + ms;
    motorArmed = true;
    setSide(M_ENA, M_IN1, M_IN2, *(volatile int32_t *)&hw.cmd_left);
    setSide(M_ENB, M_IN3, M_IN4, *(volatile int32_t *)&hw.cmd_right);
    hw.motor_on = 1;
  }
  if (hw.motor_on && !motorArmed) motorsOff();   // the SysTick cut-off already fired
}

// ---------------------------------------------------------------- I2C / MPU
bool i2cWrite(uint8_t reg, uint8_t val) {
  Wire2.beginTransmission(imuAddr);
  Wire2.write(reg);
  Wire2.write(val);
  return Wire2.endTransmission() == 0;
}

bool i2cRead(uint8_t reg, uint8_t *buf, uint8_t n) {
  Wire2.beginTransmission(imuAddr);
  Wire2.write(reg);
  if (Wire2.endTransmission(false) != 0) return false;
  if (Wire2.requestFrom(imuAddr, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire2.read();
  return true;
}

void scanAndInitImu() {
  hw.i2c_count = 0;
  hw.i2c_addrs = 0;
  imuAddr = 0;
  hw.who = 0xFF;
  hw.imu_ok = 0;
  // Both lines must be pulled high by the module, otherwise the I2C peripheral hangs: check first.
  Wire2.end();
  pinMode(I2C_SDA, INPUT_PULLDOWN);
  pinMode(I2C_SCL, INPUT_PULLDOWN);
  delay(2);
  hw.i2c_idle = (digitalRead(I2C_SDA) ? 1 : 0) | (digitalRead(I2C_SCL) ? 2 : 0);
  if (hw.i2c_idle != 3) return;   // wiring problem: a line has no pull-up
  Wire2.begin();
  Wire2.setClock(100000);
  for (uint8_t a = 0x08; a < 0x78; a++) {
    Wire2.beginTransmission(a);
    if (Wire2.endTransmission() == 0) {
      if (hw.i2c_count < 4) hw.i2c_addrs |= (uint32_t)a << (8 * hw.i2c_count);
      hw.i2c_count++;
      if ((a == 0x68 || a == 0x69) && !imuAddr) imuAddr = a;
    }
  }
  if (!imuAddr) return;
  uint8_t who;
  if (!i2cRead(0x75, &who, 1)) return;
  hw.who = who;
  i2cWrite(0x6B, 0x80);   // reset
  delay(100);
  i2cWrite(0x68, 0x07);   // signal path reset (MPU-6500 clones)
  delay(100);
  hw.imu_ok = i2cWrite(0x6B, 0x01) && i2cWrite(0x1B, 0x00) && i2cWrite(0x1C, 0x00);
}

void readImu() {
  static uint8_t failStreak = 0;
  uint8_t b[14];
  if (!i2cRead(0x3B, b, 14)) {
    hw.imu_errs++;
    if (++failStreak >= 5) {   // MPU lost (loose wire?): stop hammering the bus, re-check in 1 s
      failStreak = 0;
      hw.imu_ok = 0;
      nextScan = millis() + 1000;
    }
    return;
  }
  failStreak = 0;
  hw.imu_reads++;
  hw.ax = (int16_t)(b[0] << 8 | b[1]);
  hw.ay = (int16_t)(b[2] << 8 | b[3]);
  hw.az = (int16_t)(b[4] << 8 | b[5]);
  hw.temp = (int16_t)(b[6] << 8 | b[7]);
  hw.gx = (int16_t)(b[8] << 8 | b[9]);
  hw.gy = (int16_t)(b[10] << 8 | b[11]);
  hw.gz = (int16_t)(b[12] << 8 | b[13]);
}

// ---------------------------------------------------------------- ultrasonic
uint32_t ping(uint32_t trig, uint32_t echo) {
  digitalWrite(trig, LOW);
  delayMicroseconds(4);
  digitalWrite(trig, HIGH);
  delayMicroseconds(12);
  digitalWrite(trig, LOW);
  return pulseIn(echo, HIGH, ECHO_TIMEOUT_US);
}

uint32_t usToMm(uint32_t us) { return us * 343UL / 2000UL; }

// ---------------------------------------------------------------- main
void setup() {
  // Motors off before anything else.
  pinMode(M_IN1, OUTPUT); pinMode(M_IN2, OUTPUT); pinMode(M_IN3, OUTPUT); pinMode(M_IN4, OUTPUT);
  digitalWrite(M_IN1, LOW); digitalWrite(M_IN2, LOW); digitalWrite(M_IN3, LOW); digitalWrite(M_IN4, LOW);
  analogWriteFrequency(1000);   // L298N switches cleanly at 1 kHz
  analogWrite(M_ENA, 0);
  analogWrite(M_ENB, 0);

  hw.magic = 0x52565431;
  hw.who = 0xFF;
  pinMode(LED_PIN, OUTPUT);
  pinMode(US_F_TRIG, OUTPUT); digitalWrite(US_F_TRIG, LOW);
  pinMode(US_B_TRIG, OUTPUT); digitalWrite(US_B_TRIG, LOW);
  pinMode(US_F_ECHO, INPUT_PULLDOWN);   // pull-down only: a disconnected echo reads as timeout
  pinMode(US_B_ECHO, INPUT_PULLDOWN);
  pinMode(ENC_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(ENC_PIN), encIsr, CHANGE);

  Serial1.begin(115200);
  scanAndInitImu();   // also records whether the module's SDA/SCL pull-ups are seen
  nextScan = millis() + 5000;
  sendLine("BOOT,90,%lu", (unsigned long)hw.imu_ok);
}

void loop() {
  uint32_t now = millis();
  hw.uptime_ms = now;
  hw.loops++;
  hw.enc_edges = encEdges;
  hw.enc_level = digitalRead(ENC_PIN);

  pollMotorCmd();
  pollRx();

  if (!hw.imu_ok && (int32_t)(now - nextScan) >= 0) {
    scanAndInitImu();
    nextScan = now + 5000;
  }
  if (hw.imu_ok && (int32_t)(now - nextImu) >= 0) {
    nextImu = now + 20;
    readImu();
  }

  if ((int32_t)(now - nextPing) >= 0) {
    nextPing = now + 60;
    if (pingFront) {
      hw.front_us = ping(US_F_TRIG, US_F_ECHO);
      if (hw.front_us) hw.front_ok++; else hw.front_to++;
    } else {
      hw.back_us = ping(US_B_TRIG, US_B_ECHO);
      if (hw.back_us) hw.back_ok++; else hw.back_to++;
    }
    pingFront = !pingFront;
  }

  if ((int32_t)(now - nextTst) >= 0) {
    nextTst = now + 500;
    sendLine("TST,%lu,%lu,%lu,%lu,%lu,%ld,%ld,%ld,%ld,%ld,%ld", (unsigned long)usToMm(hw.front_us),
             (unsigned long)usToMm(hw.back_us), (unsigned long)hw.enc_edges, (unsigned long)hw.imu_ok,
             (unsigned long)hw.who, (long)hw.ax, (long)hw.ay, (long)hw.az, (long)hw.gx, (long)hw.gy,
             (long)hw.gz);
  }
  if ((int32_t)(now - nextHb) >= 0) {
    nextHb = now + 1000;
    sendLine("HB,%lu,0,%lu", (unsigned long)now, (unsigned long)hw.imu_ok);
  }

  digitalWrite(LED_PIN, (now / 250) % 2 ? LOW : HIGH);
}
