// Phase 0 proof-of-flash: PC13 LED (active-low) double-blinks like a heartbeat
// (blink-blink, pause), so it is obviously different from the factory blink and
// from the bare-metal test image (3 quick + 1 long).
const uint32_t PATTERN_MS[] = {60, 140, 60, 1000};

void setup() {
  pinMode(PC13, OUTPUT);
}

void loop() {
  for (uint8_t i = 0; i < sizeof(PATTERN_MS) / sizeof(PATTERN_MS[0]); i++) {
    digitalWrite(PC13, (i % 2 == 0) ? LOW : HIGH);  // even step = LED on
    delay(PATTERN_MS[i]);
  }
}
