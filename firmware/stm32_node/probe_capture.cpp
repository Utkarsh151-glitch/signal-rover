#include "probe_capture.h"

#if ENABLE_PROBE_CAPTURE
// TIM1 and DMA1 are driven at register level, so the Arduino core must not use TIM1
// (no analogWrite/Servo on TIM1 pins while this is enabled).

static volatile uint16_t samples[PROBE_SAMPLES];

void probe_begin() {
  RCC->APB2ENR |= RCC_APB2ENR_IOPBEN | RCC_APB2ENR_TIM1EN;
  RCC->AHBENR |= RCC_AHBENR_DMA1EN;
  // PB12..PB15 floating inputs (CNF=01, MODE=00)
  GPIOB->CRH = (GPIOB->CRH & 0x0000FFFFu) | 0x44440000u;

  TIM1->CR1 = 0;
  TIM1->PSC = 0;
  TIM1->ARR = (SystemCoreClock / PROBE_RATE_HZ) - 1;   // 72 MHz / 72 = 1 MHz
  TIM1->DIER = TIM_DIER_UDE;                          // update event -> DMA request (DMA1 Ch5)
  TIM1->EGR = TIM_EGR_UG;
  TIM1->SR = 0;
}

bool probe_start() {
  if (TIM1->CR1 & TIM_CR1_CEN) return false;
  DMA1_Channel5->CCR = 0;
  DMA1_Channel5->CPAR = (uint32_t)&GPIOB->IDR;
  DMA1_Channel5->CMAR = (uint32_t)samples;
  DMA1_Channel5->CNDTR = PROBE_SAMPLES;
  // peripheral 32-bit, memory 16-bit (keeps the low half-word), memory increment, high priority
  DMA1_Channel5->CCR = DMA_CCR_PL_1 | DMA_CCR_MSIZE_0 | DMA_CCR_PSIZE_1 | DMA_CCR_MINC | DMA_CCR_EN;
  TIM1->CNT = 0;
  TIM1->CR1 = TIM_CR1_CEN;
  return true;
}

bool probe_done() {
  if (!(TIM1->CR1 & TIM_CR1_CEN)) return true;
  if (DMA1_Channel5->CNDTR != 0) return false;
  TIM1->CR1 = 0;
  DMA1_Channel5->CCR = 0;
  return true;
}

const volatile uint16_t *probe_buffer() { return samples; }
#endif
