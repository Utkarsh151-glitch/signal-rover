// Rover phase placeholder (TB6612FNG, LM393 slot encoders, HC-SR04). Disabled until
// "start rover phase": with ROVER_ENABLED == 0 none of these pins are touched and the reserved
// link commands ($DRV, $STOP, $GOTO) are answered with $ERR,rover_disabled.
#pragma once
#include "node_config.h"

#if ROVER_ENABLED
#define MAX_DUTY 60   // percent; the motors are rated below the 2S 7.4 V pack

void rover_begin();
void rover_drive(int leftPct, int rightPct, uint32_t ms);
void rover_stop();
void rover_poll();                 // encoder / ranger bookkeeping, called every loop
float rover_encoder_dtheta_deg();  // heading increment from encoders since last call (eq. 10)
#endif
