// Copy this file to config.h (git-ignored) and fill in your values.
#pragma once

// 2.4 GHz network to survey (ESP32 has no 5 GHz). No captive-portal / login-page networks.
// The laptop running the bridge must be on the same network, without client isolation.
#define WIFI_SSID "your-2.4GHz-ssid"
#define WIFI_PASS "your-password"

// Laptop running bridge/server.py. Leave empty to auto-discover it (the bridge broadcasts on
// UDP DISCOVERY_PORT), which is easiest on a phone hotspot where the laptop IP changes.
#define BRIDGE_HOST ""
#define BRIDGE_TCP_PORT 5006
#define BRIDGE_ECHO_PORT 5005
#define DISCOVERY_PORT 5007

// Fixed BLE beacon, matched by advertised name (phones randomise their MAC address).
// nRF Connect -> Advertiser: put "Complete Local Name" in the ADVERTISING data (not only in the
// scan response). Active scan (1) also reads scan responses, which nRF Connect often uses for the name.
#define BLE_TARGET_NAME "ROVER-BEACON"
// ...or manufacturer data 0xFFFF + this tag: the laptop beacon started by bridge/server.py.
#define BLE_TARGET_MFG "SROVER"
#define BLE_ACTIVE_SCAN 1
#define BLE_SCAN_MS 3000

// Count other access points on our channel at every stop (adds ~1.5 s per stop).
#define SCAN_CO_CHANNEL 1

// Rover phase: battery on GPIO34 through a 100k / 33k divider.
#define BATTERY_SENSE 0
