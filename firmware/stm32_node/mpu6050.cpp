#include "mpu6050.h"

namespace {
const uint8_t REG_SMPLRT_DIV = 0x19;
const uint8_t REG_CONFIG = 0x1A;
const uint8_t REG_GYRO_CONFIG = 0x1B;
const uint8_t REG_ACCEL_CONFIG = 0x1C;
const uint8_t REG_ACCEL_XOUT_H = 0x3B;
const uint8_t REG_SIGNAL_PATH_RESET = 0x68;
const uint8_t REG_PWR_MGMT_1 = 0x6B;
const uint8_t REG_PWR_MGMT_2 = 0x6C;
const uint8_t REG_WHO_AM_I = 0x75;
}  // namespace

bool Mpu6050::writeReg(uint8_t reg, uint8_t val) {
  wire_.beginTransmission(addr_);
  wire_.write(reg);
  wire_.write(val);
  return wire_.endTransmission() == 0;
}

bool Mpu6050::readRegs(uint8_t reg, uint8_t *buf, uint8_t n) {
  wire_.beginTransmission(addr_);
  wire_.write(reg);
  if (wire_.endTransmission(false) != 0) return false;
  if (wire_.requestFrom(addr_, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = wire_.read();
  return true;
}

bool Mpu6050::begin() {
  if (!readRegs(REG_WHO_AM_I, &who_, 1)) return false;
  // 0x68 = MPU-6050; clone/compatible parts answer 0x70/0x71/0x72/0x73/0x98 with the same registers.
  if (who_ != 0x68 && who_ != 0x70 && who_ != 0x71 && who_ != 0x72 && who_ != 0x73 && who_ != 0x98)
    return false;
  if (!writeReg(REG_PWR_MGMT_1, 0x80)) return false;   // device reset
  delay(100);
  writeReg(REG_SIGNAL_PATH_RESET, 0x07);               // MPU-6500 needs gyro/accel/temp paths reset too
  delay(100);
  return writeReg(REG_PWR_MGMT_1, 0x01) &&             // wake, PLL on gyro X
         writeReg(REG_PWR_MGMT_2, 0x00) &&             // all accel + gyro axes on (not standby)
         writeReg(REG_CONFIG, 0x03) &&                 // DLPF_CFG=3: gyro 42 Hz, accel 44 Hz, 1 kHz internal
         writeReg(REG_SMPLRT_DIV, 1000 / 200 - 1) &&   // 1 kHz / (1+4) = 200 Hz
         writeReg(REG_GYRO_CONFIG, 0x00) &&            // +-250 dps (131 LSB/dps)
         writeReg(REG_ACCEL_CONFIG, 0x00);             // +-2 g
}

bool Mpu6050::read(ImuSample &s) {
  uint8_t b[14];
  if (!readRegs(REG_ACCEL_XOUT_H, b, sizeof(b))) return false;
  int16_t *dst[7] = {&s.ax, &s.ay, &s.az, &s.temp, &s.gx, &s.gy, &s.gz};
  for (uint8_t i = 0; i < 7; i++) *dst[i] = (int16_t)((b[2 * i] << 8) | b[2 * i + 1]);
  return true;
}

void i2c_bus_recover(uint32_t sdaPin, uint32_t sclPin) {
  pinMode(sdaPin, INPUT_PULLUP);
  pinMode(sclPin, OUTPUT_OPEN_DRAIN);
  for (uint8_t i = 0; i < 9 && digitalRead(sdaPin) == LOW; i++) {
    digitalWrite(sclPin, LOW);
    delayMicroseconds(5);
    digitalWrite(sclPin, HIGH);
    delayMicroseconds(5);
  }
  // STOP condition: SDA low -> high while SCL high
  pinMode(sdaPin, OUTPUT_OPEN_DRAIN);
  digitalWrite(sdaPin, LOW);
  delayMicroseconds(5);
  digitalWrite(sclPin, HIGH);
  delayMicroseconds(5);
  digitalWrite(sdaPin, HIGH);
  delayMicroseconds(5);
  pinMode(sdaPin, INPUT);
  pinMode(sclPin, INPUT);
}
