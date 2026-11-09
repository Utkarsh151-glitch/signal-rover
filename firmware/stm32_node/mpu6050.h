// Minimal register-level MPU-6050 driver (no external library).
#pragma once
#include <Arduino.h>
#include <Wire.h>

struct ImuSample {
  int16_t ax, ay, az, temp, gx, gy, gz;
  float gzDps() const { return gz / 131.0f; }              // +-250 dps range
};

class Mpu6050 {
public:
  Mpu6050(TwoWire &wire, uint8_t addr) : wire_(wire), addr_(addr) {}
  // Probes WHO_AM_I and configures: 200 Hz sample rate, DLPF ~42 Hz, gyro +-250 dps, accel +-2 g.
  bool begin();
  bool read(ImuSample &s);
  uint8_t whoAmI() const { return who_; }
  // Datasheet formulas: MPU-6050 (0x68) vs MPU-6500-family clones (0x70 and others).
  float tempC(const ImuSample &s) const {
    return who_ == 0x68 ? s.temp / 340.0f + 36.53f : s.temp / 333.87f + 21.0f;
  }

private:
  bool writeReg(uint8_t reg, uint8_t val);
  bool readRegs(uint8_t reg, uint8_t *buf, uint8_t n);
  TwoWire &wire_;
  uint8_t addr_;
  uint8_t who_ = 0;
};

// Clock SCL manually until a slave that was cut off mid-byte releases SDA.
void i2c_bus_recover(uint32_t sdaPin, uint32_t sclPin);
