// Pin map and constants for the STM32 measurement node (matches Table I of the paper).
#pragma once
#include <Arduino.h>

#define FW_VERSION 1

// Feature switches (compiled out by default).
#ifndef ENABLE_PROBE_CAPTURE
#define ENABLE_PROBE_CAPTURE 0   // TIM1 update -> DMA1 Ch5 sampling of PB12..PB15 (paper Section IV)
#endif
#ifndef ROVER_ENABLED
#define ROVER_ENABLED 1          // remote-control rover: L298N motors, one LM393 encoder, front HC-SR04
#endif

// Link to ESP32: USART1, PA9 = TX -> ESP32 GPIO16, PA10 = RX <- ESP32 GPIO17
#define LINK_SERIAL Serial1
#define LINK_BAUD 115200

// MPU-6050 on I2C2: PB10 = SCL, PB11 = SDA
#define IMU_SDA_PIN PB11
#define IMU_SCL_PIN PB10
#define IMU_I2C_HZ 400000
#define IMU_ADDR 0x68

// On-board LED (active low). Status only: the L298N has no STBY pin.
#define LED_PIN PC13

// Rover (L298N). Channel A = both left motors (OUT1/OUT2), channel B = both right motors (OUT3/OUT4).
// rover.cpp's SysTick cut-off writes TIM2 CCR1/CCR2 and GPIOB BRR bits 0/1/8/9 directly:
// keep ENA/ENB on PA0/PA1 and IN1..IN4 on PB0/PB1/PB8/PB9.
#define MOTOR_ENA_PIN PA0    // TIM2 CH1 PWM (left speed)
#define MOTOR_ENB_PIN PA1    // TIM2 CH2 PWM (right speed)
#define MOTOR_IN1_PIN PB0    // left direction
#define MOTOR_IN2_PIN PB1
#define MOTOR_IN3_PIN PB8    // right direction
#define MOTOR_IN4_PIN PB9
#define MOTOR_PWM_HZ 1000    // the L298N's bipolar outputs switch cleanly at 1 kHz
#define ENC_PIN PA6          // LM393 D0, the only wheel encoder (3.3 V supply: PA6 is not 5 V tolerant)
#define ENC_ON_LEFT 1        // 1 = the slotted disk is on a left wheel (wiring guide: front-left)
#define US_TRIG_PIN PA2      // front HC-SR04
#define US_ECHO_PIN PB7      // EXTI7, 5 V-tolerant (FT): direct wire, no divider
// Spare: PA4, PA5, PA7, PA8, PB5, PB6.
// PA13 / PA14 = SWD: never reuse. PB12..PB15 = probe CH0..CH3: never reuse.

// Timing
#define IMU_RATE_HZ 200
#define BOOT_CAL_MS 2000          // board must be still for gyro bias at boot
#define DWELL_MS_DEFAULT 1500
#define HB_MS_DEFAULT 1000
#define IMU_RETRY_MS 5000         // re-probe a missing MPU-6050
#define STILL_GYRO_SD_DPS 0.6f    // max gyro-Z std-dev for accepting a new bias estimate
