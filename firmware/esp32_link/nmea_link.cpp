#include "nmea_link.h"
#include <stdarg.h>
#include <stdlib.h>

uint8_t nmea_checksum(const char *s, size_t len) {
  uint8_t cs = 0;
  for (size_t i = 0; i < len; i++) cs ^= (uint8_t)s[i];
  return cs;
}

long LinkMessage::num(uint8_t i, long fallback) const {
  if (i >= count || !field[i][0]) return fallback;
  char *end;
  long v = strtol(field[i], &end, 10);
  return *end ? fallback : v;
}

void NmeaLink::begin(uint32_t baud) { port_.begin(baud); }

bool NmeaLink::poll(LinkMessage &out) {
  while (port_.available()) {
    char c = (char)port_.read();
    if (c == '$') {               // start of frame always resyncs
      len_ = 0;
      overflow_ = false;
      line_[len_++] = c;
    } else if (c == '\n') {
      bool ok = len_ > 0 && !overflow_ && finishLine(out);
      if (len_ > 0 && !ok) errors_++;
      len_ = 0;
      overflow_ = false;
      if (ok) return true;
    } else if (c == '\r') {
      // ignored
    } else if (len_ > 0) {
      if (len_ < LINK_MAX_LINE - 1) line_[len_++] = c;
      else overflow_ = true;
    }
  }
  return false;
}

bool NmeaLink::finishLine(LinkMessage &out) {
  // line_ = "$BODY*HH"
  if (len_ < 5 || line_[len_ - 3] != '*') return false;
  size_t bodyLen = len_ - 4;
  char hex[3] = {line_[len_ - 2], line_[len_ - 1], 0};
  char *end;
  long want = strtol(hex, &end, 16);
  if (*end || want != nmea_checksum(line_ + 1, bodyLen)) return false;

  memcpy(raw_, line_, len_);
  raw_[len_] = 0;
  memcpy(out.buf, line_ + 1, bodyLen);
  out.buf[bodyLen] = 0;
  out.count = 0;
  char *p = out.buf;
  out.field[out.count++] = p;
  for (; *p; p++) {
    if (*p == ',') {
      *p = 0;
      if (out.count == LINK_MAX_FIELDS) return false;
      out.field[out.count++] = p + 1;
    }
  }
  return out.field[0][0] != 0;
}

void NmeaLink::sendf(const char *fmt, ...) {
  char body[LINK_MAX_LINE];
  va_list ap;
  va_start(ap, fmt);
  int n = vsnprintf(body, sizeof(body) - 6, fmt, ap);
  va_end(ap);
  if (n < 0) return;
  if (n > (int)sizeof(body) - 7) n = sizeof(body) - 7;
  char tail[6];
  snprintf(tail, sizeof(tail), "*%02X\n", nmea_checksum(body, n));
  port_.write('$');
  port_.write((const uint8_t *)body, n);
  port_.write((const uint8_t *)tail, 4);
}
