#include "ble_probe.h"
#include <NimBLEDevice.h>
#include <set>
#include <string>

namespace {
// Filled from the NimBLE host task while scanning, read after the scan has stopped.
struct ScanAccumulator : public NimBLEScanCallbacks {
  std::string target;
  std::set<std::string> addresses;
  uint32_t n = 0;
  double sum = 0, sumSq = 0;

  void reset(const char *name) {
    target = name;
    addresses.clear();
    n = 0;
    sum = sumSq = 0;
  }

  void onResult(const NimBLEAdvertisedDevice *dev) override {
    addresses.insert(dev->getAddress().toString());
    if (dev->haveName() && dev->getName() == target) {
      int rssi = dev->getRSSI();
      n++;
      sum += rssi;
      sumSq += (double)rssi * rssi;
    }
  }
};

ScanAccumulator acc;
}  // namespace

void ble_begin() {
  NimBLEDevice::init("");
  NimBLEScan *scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&acc, true);   // true: report every advertisement, not only new devices
  scan->setDuplicateFilter(false);
  scan->setInterval(100);
  scan->setWindow(100);
}

BleResult ble_scan(uint32_t ms, const char *targetName, bool active) {
  NimBLEScan *scan = NimBLEDevice::getScan();
  acc.reset(targetName);
  scan->setActiveScan(active);
  scan->clearResults();
  scan->start(ms, false, true);
  uint32_t t0 = millis();
  while (scan->isScanning() && millis() - t0 < ms + 1000) delay(20);
  scan->stop();
  scan->clearResults();

  BleResult r{};
  r.devices = acc.addresses.size();
  r.samples = acc.n;
  r.seen = acc.n > 0;
  if (r.seen) {
    r.rssiMean = acc.sum / acc.n;
    double var = acc.n > 1 ? (acc.sumSq - acc.sum * acc.sum / acc.n) / (acc.n - 1) : 0;
    r.rssiSd = var > 0 ? sqrt(var) : 0;
  }
  return r;
}
