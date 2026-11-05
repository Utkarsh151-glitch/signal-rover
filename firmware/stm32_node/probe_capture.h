// Optional 4-channel logic capture on PB12..PB15 (paper Section IV).
// TIM1 update event (1 MS/s) triggers DMA1 Channel 5, which copies GPIOB->IDR (32-bit read)
// into a 16-bit buffer. Compiled out unless ENABLE_PROBE_CAPTURE is 1 in node_config.h.
#pragma once
#include "node_config.h"

#if ENABLE_PROBE_CAPTURE
#define PROBE_SAMPLES 2048
#define PROBE_RATE_HZ 1000000

void probe_begin();
bool probe_start();           // false if a capture is already running
bool probe_done();
// Bits 12..15 of each sample are CH0..CH3.
const volatile uint16_t *probe_buffer();
#endif
