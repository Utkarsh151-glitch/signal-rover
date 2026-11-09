// Pin map and constants for the STM32 measurement node (matches Table I of the paper).
#pragma once
#include <Arduino.h>

#define FW_VERSION 1

// Feature switches (compiled out by default).
#ifndef ENABLE_PROBE_CAPTURE
#define ENABLE_PROBE_CAPTURE 0   // TIM1 update -> DMA1 Ch5 sampling of PB12..PB15 (paper Section IV)
#endif
#ifndef ROVER_ENABLED
#define ROVER_ENABLED 0          // TB6612 motors, LM393 encoders, HC-SR04 rangers (phase 2)
#endif

// Link to ESP32: USART1, PA9 = TX -> ESP32 GPIO16, PA10 = RX <- ESP32 GPIO17
#define LINK_SERIAL Serial1
#define LINK_BAUD 115200

// MPU-6050 on I2C2: PB10 = SCL, PB11 = SDA
#define IMU_SDA_PIN PB11
#define IMU_SCL_PIN PB10
#define IMU_I2C_HZ 400000
#define IMU_ADDR 0x68

// On-board LED (active low). Shared with TB6612 STBY in the rover phase.
#define LED_PIN PC13

// Rover phase pins (reserved, unused while ROVER_ENABLED == 0)
#define MOTOR_PWMA_PIN PA0   // TIM2 CH1, 20 kHz
#define MOTOR_PWMB_PIN PA1   // TIM2 CH2
#define MOTOR_AIN1_PIN PB0
#define MOTOR_AIN2_PIN PB1
#define MOTOR_BIN1_PIN PB8
#define MOTOR_BIN2_PIN PB9
#define MOTOR_STBY_PIN PC13
#define ENC_LEFT_PIN PA6     // TIM3 CH1 (PA7 reserved for a B channel)
#define ENC_RIGHT_PIN PB6    // TIM4 CH1 (unused: rover has one encoder)
#define US_TRIG_F_PIN PA2
#define US_TRIG_L_PIN PA4
#define US_TRIG_R_PIN PB5
#define US_ECHO_F_PIN PB7    // EXTI7, 5 V-tolerant (FT): direct wire, no divider
#define US_ECHO_L_PIN PA5    // EXTI5
#define US_ECHO_R_PIN PA8    // EXTI8, 5 V-tolerant (FT): direct wire, no divider
// PA13 / PA14 = SWD: never reuse. PB12..PB15 = probe CH0..CH3: never reuse.

// Timing
#define IMU_RATE_HZ 200
#define BOOT_CAL_MS 2000          // board must be still for gyro bias at boot
#define DWELL_MS_DEFAULT 1500
#define HB_MS_DEFAULT 1000
#define IMU_RETRY_MS 5000         // re-probe a missing MPU-6050
#define STILL_GYRO_SD_DPS 0.6f    // max gyro-Z std-dev for accepting a new bias estimate
