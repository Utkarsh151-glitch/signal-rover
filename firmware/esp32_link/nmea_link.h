// NMEA-style line link: "$TYPE,f1,f2*CS\n", CS = XOR of bytes between '$' and '*'.
#pragma once
#include <Arduino.h>

#define LINK_MAX_LINE 96
#define LINK_MAX_FIELDS 12

struct LinkMessage {
  char buf[LINK_MAX_LINE];          // fields are NUL-terminated in place
  const char *field[LINK_MAX_FIELDS];
  uint8_t count;                     // field[0] is the type, e.g. "MEAS"
  long num(uint8_t i, long fallback = 0) const;
};

uint8_t nmea_checksum(const char *s, size_t len);

class NmeaLink {
public:
  explicit NmeaLink(HardwareSerial &port) : port_(port) {}
  void begin(uint32_t baud);
  // Non-blocking: consumes available bytes; returns true when a valid line is in `out`.
  bool poll(LinkMessage &out);
  // Send "$<body>*CS\n"; body is printf-formatted without the '$'.
  void sendf(const char *fmt, ...);
  uint32_t errors() const { return errors_; }
  const char *raw() const { return raw_; }   // last valid line, e.g. "$HB,1000,0,1*1D"

private:
  char raw_[LINK_MAX_LINE] = {0};
  bool finishLine(LinkMessage &out);
  HardwareSerial &port_;
  char line_[LINK_MAX_LINE];
  uint8_t len_ = 0;
  bool overflow_ = false;
  uint32_t errors_ = 0;
};
