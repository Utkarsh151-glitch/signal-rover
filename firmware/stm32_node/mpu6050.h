// Minimal register-level MPU-6050 driver (no external library).
#pragma once
#include <Arduino.h>
#include <Wire.h>

struct ImuSample {
  int16_t ax, ay, az, temp, gx, gy, gz;
  float gzDps() const { return gz / 131.0f; }              // +-250 dps range
  float tempC() const { return temp / 340.0f + 36.53f; }    // MPU-6050 datasheet formula
};

class Mpu6050 {
public:
  Mpu6050(TwoWire &wire, uint8_t addr) : wire_(wire), addr_(addr) {}
  // Probes WHO_AM_I and configures: 200 Hz sample rate, DLPF ~42 Hz, gyro +-250 dps, accel +-2 g.
  bool begin();
  bool read(ImuSample &s);
  uint8_t whoAmI() const { return who_; }

private:
  bool writeReg(uint8_t reg, uint8_t val);
  bool readRegs(uint8_t reg, uint8_t *buf, uint8_t n);
  TwoWire &wire_;
  uint8_t addr_;
  uint8_t who_ = 0;
};

// Clock SCL manually until a slave that was cut off mid-byte releases SDA.
void i2c_bus_recover(uint32_t sdaPin, uint32_t sclPin);
