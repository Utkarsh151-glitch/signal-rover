// Passive BLE scan: RSSI statistics of one named beacon plus a count of all devices seen.
#pragma once
#include <Arduino.h>

struct BleResult {
  bool seen;          // target beacon heard at least once
  float rssiMean;     // dBm
  float rssiSd;
  uint16_t samples;   // advertisements received from the target
  uint16_t devices;   // distinct addresses heard in the window
  String names;       // distinct advertised names heard, comma-separated (diagnostics)
};

void ble_begin();
// Blocks the calling task for `ms` (run it from the measurement task, not loop()).
// The beacon matches if its name equals targetName OR its manufacturer data is
// company 0xFFFF + mfgTag (how the laptop beacon identifies itself; Windows can't set a name).
BleResult ble_scan(uint32_t ms, const char *targetName, const char *mfgTag, bool active);
