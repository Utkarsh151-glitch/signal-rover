// Link test to the access point (paper eq. 12): Ntx ICMP echoes to the Wi-Fi gateway.
// Pinging the router, not the laptop, keeps the laptop's own Wi-Fi hop and load out of the
// measurement, so loss / RTT describe the node's link at this spot.
#pragma once
#include <Arduino.h>

struct PingResult {
  uint32_t ntx, nrx;
  float lossPct;
  float mean, median, min, max, jitter;   // ms; jitter = standard deviation; NAN when nrx == 0
};

// Blocks the calling task (worst case ~ntx * timeoutMs when everything is lost).
PingResult router_ping(IPAddress target, uint32_t ntx, uint32_t intervalMs, uint32_t timeoutMs);
