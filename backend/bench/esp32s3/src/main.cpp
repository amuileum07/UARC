#include "protocol.h"
#include "source_id.h"

#ifdef ARDUINO
#include <Arduino.h>

#ifndef UARC_USB_BOARD
#error "Use the isolated UARC PlatformIO configuration"
#endif
#define UARC_STRINGIFY_(x) #x
#define UARC_STRINGIFY(x) UARC_STRINGIFY_(x)
constexpr char hello[] = "UARC-BENCH/2 " UARC_STRINGIFY(UARC_USB_BOARD)
                         " 5000 " UARC_SOURCE_ID "\n";
static_assert(sizeof(hello) <= 128, "USB identity exceeds the host line limit");
static bool started = false, failed = false;
static uint32_t last_hello = 0;

void setup() {
  Serial.begin(921600);
  prepare();
}

void loop() {
  if (failed) { delay(20); return; }
  if (!started && Serial && millis() - last_hello >= 200) {
    Serial.write(reinterpret_cast<const uint8_t *>(hello), sizeof(hello) - 1);
    last_hello = millis();
  }
  if (Serial.available() < int(sizeof(Request))) return;
  Request input{};
  Reply output{};
  started = true;
  if (Serial.readBytes(reinterpret_cast<char *>(&input), sizeof(input)) != sizeof(input)) {
    failed = true;
    return;
  }
  const uint32_t start = micros();
  if (!step(input, output)) { failed = true; return; }
  output.step_us = micros() - start;
  seal(output);
  if (Serial.write(reinterpret_cast<const uint8_t *>(&output), sizeof(output)) != sizeof(output))
    failed = true;
#if defined(ARDUINO_TEENSY40) || defined(ARDUINO_TEENSY41)
  Serial.send_now();
#endif
}
#else
#include <chrono>
#include <cstdio>
#ifdef UARC_OFFLINE
constexpr char hello[] = "UARC-OFFLINE/1 5000 " UARC_SOURCE_ID "\n";
#else
constexpr char hello[] = "UARC-BENCH/1 5000 " UARC_SOURCE_ID "\n";
#endif
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

int main() {
#ifdef _WIN32
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  using namespace std::chrono;
#ifndef UARC_OFFLINE
  prepare();
#endif
  std::fputs(hello, stdout);
  std::fflush(stdout);
  Request input{};
  Reply output{};
  while (std::fread(&input, 1, sizeof(input), stdin) == sizeof(input)) {
    const auto start = steady_clock::now();
    if (!step(input, output)) return 2;
    output.step_us = duration_cast<microseconds>(steady_clock::now() - start).count();
    seal(output);
    if (std::fwrite(&output, 1, sizeof(output), stdout) != sizeof(output)) return 3;
    std::fflush(stdout);
  }
  return std::feof(stdin) ? 0 : 4;
}
#endif
