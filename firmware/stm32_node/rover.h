// Remote-control rover: L298N motors, one LM393 wheel encoder, front HC-SR04.
// With ROVER_ENABLED == 0 none of these pins are touched and $DRV is answered with $ERR,rover_disabled.
//
// Safety (all on the STM32, independent of Wi-Fi):
//  - dead-man: every $DRV keeps the motors on for at most its ttl (<= DRV_TTL_MAX_MS). The phone repeats
//    the command every 100 ms while the joystick is held; if anything in the chain stops, so do the motors.
//    The cut-off runs in the 1 kHz SysTick interrupt, so a stalled loop() cannot keep them running.
//  - obstacle: forward motion is refused while the front sensor reads < OBSTACLE_MM (turning and reverse
//    still work), and a running forward command is stopped as soon as something comes that close.
#pragma once
#include "node_config.h"

#if ROVER_ENABLED
#define MAX_DUTY 80           // percent; 2S pack minus the L298N's ~2 V drop -> ~5 V average on 3-6 V TT motors
#define DRV_TTL_MAX_MS 1000
#define OBSTACLE_MM 200
#define OBSTACLE_CLEAR_MM 250 // hysteresis: forward allowed again above this
#define WHEEL_DIAM_MM 65.0f   // standard TT wheel
#define ENC_SLOTS 20          // slots in the encoder disk (CHANGE interrupt -> 2 edges per slot)
#define POSE_MS 100           // $POS rate

void rover_begin();
void rover_drive(int leftPct, int rightPct, uint32_t ttlMs);
void rover_stop();
void rover_tick_1ms();          // call from the SysTick callback
void rover_poll(float thetaDeg);  // ultrasonic + odometry, every loop()
void rover_zero();              // the current position becomes (0, 0)
long rover_x_mm();
long rover_y_mm();
long rover_front_mm();          // -1 = nothing within ~4 m (or no sensor)
uint8_t rover_flags();          // bit0 motors on, bit1 forward blocked by an obstacle
uint32_t rover_enc_edges();
#endif
