#include "ble_probe.h"
#include <NimBLEDevice.h>
#include <set>
#include <string>

namespace {
// Filled from the NimBLE host task while scanning, read after the scan has stopped.
struct ScanAccumulator : public NimBLEScanCallbacks {
  std::string target;
  std::string mfg;   // expected manufacturer data incl. company id
  std::set<std::string> addresses;
  std::set<std::string> names;
  uint32_t n = 0;
  double sum = 0, sumSq = 0;

  void reset(const char *name, const char *tag) {
    target = name;
    mfg = std::string(2, '\xFF') + tag;   // company id 0xFFFF (little endian) + ASCII tag
    addresses.clear();
    names.clear();
    n = 0;
    sum = sumSq = 0;
  }

  void onResult(const NimBLEAdvertisedDevice *dev) override {
    addresses.insert(dev->getAddress().toString());
    if (dev->haveName() && names.size() < 12) names.insert(dev->getName());
    bool byName = dev->haveName() && !target.empty() && dev->getName() == target;
    bool byMfg = dev->haveManufacturerData() && dev->getManufacturerData() == mfg;
    if (byName || byMfg) {
      int rssi = dev->getRSSI();
      n++;
      sum += rssi;
      sumSq += (double)rssi * rssi;
    }
  }
};

ScanAccumulator acc;
}  // namespace

// Bluetooth is only switched on for the scan itself. While the BT controller is up, ESP-IDF forces
// Wi-Fi modem sleep (coexistence), which adds 100-300 ms to RTTs and drops echoes - that would put the
// power-save timer, not the link, into the latency/loss maps.
void ble_begin() {}

BleResult ble_scan(uint32_t ms, const char *targetName, const char *mfgTag, bool active) {
  NimBLEDevice::init("");
  NimBLEScan *scan = NimBLEDevice::getScan();
  scan->setScanCallbacks(&acc, true);   // true: report every advertisement, not only new devices
  scan->setDuplicateFilter(false);
  scan->setInterval(100);
  scan->setWindow(100);
  acc.reset(targetName, mfgTag);
  scan->setActiveScan(active);
  scan->start(ms, false, true);
  uint32_t t0 = millis();
  while (scan->isScanning() && millis() - t0 < ms + 1000) delay(20);
  scan->stop();
  scan->clearResults();
  NimBLEDevice::deinit(true);   // BT controller off again

  BleResult r{};
  r.devices = acc.addresses.size();
  r.samples = acc.n;
  for (const std::string &name : acc.names) {
    if (r.names.length()) r.names += ',';
    r.names += name.c_str();
  }
  r.seen = acc.n > 0;
  if (r.seen) {
    r.rssiMean = acc.sum / acc.n;
    double var = acc.n > 1 ? (acc.sumSq - acc.sum * acc.sum / acc.n) / (acc.n - 1) : 0;
    r.rssiSd = var > 0 ? sqrt(var) : 0;
  }
  return r;
}
