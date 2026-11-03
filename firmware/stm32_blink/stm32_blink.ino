// Phase 0 proof-of-flash: PC13 LED (active-low) blinks fast-fast-fast-SLOW,
// so it is obviously different from any factory blink.
const uint32_t PATTERN_MS[] = {80, 120, 80, 120, 80, 120, 700, 700};

void setup() {
  pinMode(PC13, OUTPUT);
}

void loop() {
  for (uint8_t i = 0; i < sizeof(PATTERN_MS) / sizeof(PATTERN_MS[0]); i++) {
    digitalWrite(PC13, (i % 2 == 0) ? LOW : HIGH);  // even step = LED on
    delay(PATTERN_MS[i]);
  }
}
