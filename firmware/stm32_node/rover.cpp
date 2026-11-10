#include "rover.h"

#if ROVER_ENABLED
namespace {
// dead-man state, shared with the SysTick interrupt
volatile uint32_t stopAt = 0;
volatile bool armed = false;

volatile uint32_t encEdges = 0;
volatile uint32_t echoRiseUs = 0, echoWidthUs = 0;
volatile bool echoDone = false;

int appliedL = 0, appliedR = 0;
int moveL = 0, moveR = 0;   // last non-zero command: odometry while the wheels coast to a stop
bool blocked = false;
uint8_t closeCount = 0;
long frontMm = -1;
uint32_t pingAtMs = 0;
bool pingPending = false;
uint32_t encSeen = 0;
float xMm = 0, yMm = 0;
const float MM_PER_EDGE = PI * WHEEL_DIAM_MM / (2.0f * ENC_SLOTS);

void encIsr() { encEdges++; }

void echoIsr() {
  uint32_t now = micros();
  if (digitalRead(US_ECHO_PIN)) {
    echoRiseUs = now;
  } else {
    echoWidthUs = now - echoRiseUs;
    echoDone = true;
  }
}

void setSide(uint32_t en, uint32_t a, uint32_t b, int pct) {
  digitalWrite(a, pct > 0 ? HIGH : LOW);
  digitalWrite(b, pct < 0 ? HIGH : LOW);
  analogWrite(en, abs(pct) * 255 / 100);
}

void apply(int l, int r) {
  appliedL = l;
  appliedR = r;
  setSide(MOTOR_ENA_PIN, MOTOR_IN1_PIN, MOTOR_IN2_PIN, l);
  setSide(MOTOR_ENB_PIN, MOTOR_IN3_PIN, MOTOR_IN4_PIN, r);
  if (l || r) {
    moveL = l;
    moveR = r;
  }
}

bool forward(int l, int r) { return l + r > 0; }   // net forward motion (a turn on the spot is 0)

void serviceUltrasonic() {
  uint32_t now = millis();
  if (echoDone) {
    echoDone = false;
    pingPending = false;
    uint32_t w = echoWidthUs;
    frontMm = w > 25000 ? -1 : (long)(w * 343UL / 2000UL);   // > 25 ms = beyond ~4.3 m / "no object"
  } else if (pingPending && now - pingAtMs > 70) {
    pingPending = false;   // no echo at all: sensor missing or miswired
    frontMm = -1;
  }
  if (!pingPending && now - pingAtMs >= 60) {
    digitalWrite(US_TRIG_PIN, HIGH);
    delayMicroseconds(12);
    digitalWrite(US_TRIG_PIN, LOW);
    pingAtMs = now;
    pingPending = true;
    // obstacle decision once per reading: two close readings in a row to ignore a single bad echo
    bool close = frontMm >= 0 && frontMm < OBSTACLE_MM;
    closeCount = close ? min(closeCount + 1, 2) : 0;
    if (closeCount >= 2) blocked = true;
    else if (frontMm < 0 || frontMm >= OBSTACLE_CLEAR_MM) blocked = false;
  }
}
}  // namespace

void rover_begin() {
  pinMode(MOTOR_IN1_PIN, OUTPUT);
  pinMode(MOTOR_IN2_PIN, OUTPUT);
  pinMode(MOTOR_IN3_PIN, OUTPUT);
  pinMode(MOTOR_IN4_PIN, OUTPUT);
  analogWriteFrequency(MOTOR_PWM_HZ);
  apply(0, 0);
  pinMode(ENC_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(ENC_PIN), encIsr, CHANGE);
  pinMode(US_TRIG_PIN, OUTPUT);
  digitalWrite(US_TRIG_PIN, LOW);
  pinMode(US_ECHO_PIN, INPUT_PULLDOWN);   // pull-DOWN only: B7 sees the sensor's 5 V
  attachInterrupt(digitalPinToInterrupt(US_ECHO_PIN), echoIsr, CHANGE);
}

void rover_drive(int l, int r, uint32_t ttlMs) {
  l = constrain(l, -MAX_DUTY, MAX_DUTY);
  r = constrain(r, -MAX_DUTY, MAX_DUTY);
  if (blocked && forward(l, r)) l = r = 0;
  if (!l && !r) {
    rover_stop();
    return;
  }
  if (ttlMs > DRV_TTL_MAX_MS) ttlMs = DRV_TTL_MAX_MS;
  armed = false;
  stopAt = HAL_GetTick() + ttlMs;
  armed = true;
  apply(l, r);
}

void rover_stop() {
  armed = false;
  apply(0, 0);
}

void rover_tick_1ms() {
  if (armed && (int32_t)(HAL_GetTick() - stopAt) >= 0) {
    TIM2->CCR1 = 0;   // ENA duty 0
    TIM2->CCR2 = 0;   // ENB duty 0
    GPIOB->BRR = (1u << 0) | (1u << 1) | (1u << 8) | (1u << 9);   // IN1..IN4 low
    armed = false;
  }
}

void rover_poll(float thetaDeg) {
  if (!armed && (appliedL || appliedR)) apply(0, 0);   // the SysTick cut-off fired: sync our state
  serviceUltrasonic();
  if (blocked && forward(appliedL, appliedR)) rover_stop();

  // Odometry with one encoder: the disk gives this side's distance; the rover centre moves
  // (L + R) / 2, so scale by the commanded ratio. Heading comes from the gyro.
  uint32_t e = encEdges;
  uint32_t de = e - encSeen;
  encSeen = e;
  int encCmd = ENC_ON_LEFT ? moveL : moveR;
  if (de && encCmd) {
    float ratio = constrain((moveL + moveR) / (2.0f * encCmd), -2.0f, 2.0f);
    float d = de * MM_PER_EDGE * ratio;   // signed: the encoder side's direction is the commanded one
    float th = thetaDeg * DEG_TO_RAD;
    xMm += d * cosf(th);
    yMm += d * sinf(th);
  }
}

void rover_zero() { xMm = yMm = 0; }
long rover_x_mm() { return lroundf(xMm); }
long rover_y_mm() { return lroundf(yMm); }
long rover_front_mm() { return frontMm; }
uint8_t rover_flags() { return (armed ? 1 : 0) | (blocked ? 2 : 0); }
uint32_t rover_enc_edges() { return encEdges; }
#endif
