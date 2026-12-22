// Only flight_core.cpp sees this replacement HAL. The USB endpoint needs
// the real framework in its own translation unit, without any control code.
#ifndef UARC_ISOLATED_CORE
#include_next <Arduino.h>
#else
#pragma once
#define IRAM_ATTR
#define pdMS_TO_TICKS(ms) (ms)
using BaseType_t = int;
using UBaseType_t = unsigned;
using TickType_t = uint32_t;
using TaskHandle_t = void *;
using std::max;
using std::min;
constexpr int LOW = 0, HIGH = 1, INPUT = 0, INPUT_PULLUP = 2, OUTPUT = 3;
constexpr int INPUT_PULLDOWN = 4;
constexpr double PI = 3.14159265358979323846;
constexpr int HEX = 16, ADC_11db = 0, pdTRUE = 1, pdFALSE = 0, pdPASS = 1;
#ifdef UARC_VIRTUAL_DRIVERS
using ::Stream;
using ::Serial;
#else
struct Stream {
  void begin(int) {}
  template<class... Args> void print(Args...) {}
  template<class... Args> void println(Args...) {}
} Serial;
#endif

// The firmware clock is the frame sequence, independent of host scheduler jitter.
static Request frame{};
static uint32_t clock_us = 0;
static bool output_attempted = false;
uint32_t micros() { return clock_us; }
uint32_t millis() { return clock_us / 1000; }
void delay(uint32_t) {}
#ifdef UARC_OFFLINE
constexpr int CHANGE = 1;
using portMUX_TYPE = int;
constexpr int portMUX_INITIALIZER_UNLOCKED = 0;
void portENTER_CRITICAL_ISR(int *) {}
void portEXIT_CRITICAL_ISR(int *) {}
void portENTER_CRITICAL(int *) {}
void portEXIT_CRITICAL(int *) {}
int digitalPinToInterrupt(int pin) { return pin; }
static void (*pwm_edge)() = nullptr;
static int pwm_level = LOW;
void attachInterrupt(int pin, void (*edge)(), int) {
  if (pin == FLIGHT_MC06_PWM_PIN) pwm_edge = edge;
}
#endif
int digitalRead(int pin) {
#ifdef UARC_OFFLINE
  if (pin == FLIGHT_MC06_PWM_PIN) return pwm_level;
#endif
  if (pin == FLIGHT_ARM_PIN) return (frame.flags & 1) ? LOW : HIGH;
  if (pin == FLIGHT_LAUNCH_WIRE_PIN) return (frame.flags & 2) ? HIGH : LOW;
  return HIGH;
}
void pinMode(int, int mode) { if (mode == OUTPUT) output_attempted = true; }
void digitalWrite(int, int) { output_attempted = true; }
void analogReadResolution(int) {}
void analogSetPinAttenuation(int, int) {}
unsigned analogReadMilliVolts(int) { return 0; }
int constrain(int value, int low, int high) { return std::clamp(value, low, high); }
void interrupts() {}
void noInterrupts() {}
#endif
