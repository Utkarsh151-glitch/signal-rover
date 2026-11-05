// Mean / min / max / sample standard deviation accumulator.
#pragma once
#include <Arduino.h>

struct Stats {
  uint32_t n = 0;
  double sum = 0, sumSq = 0, mn = 1e9, mx = -1e9;
  void add(double v) {
    n++;
    sum += v;
    sumSq += v * v;
    if (v < mn) mn = v;
    if (v > mx) mx = v;
  }
  double mean() const { return n ? sum / n : 0; }
  double sd() const { return n > 1 ? sqrt(max(0.0, (sumSq - sum * sum / n) / (n - 1))) : 0; }
};
