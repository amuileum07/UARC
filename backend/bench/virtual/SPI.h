#pragma once
#include "Wire.h"

enum BitOrder { LSBFIRST, MSBFIRST };
constexpr byte SPI_MODE0 = 0, SPI_MODE1 = 1, SPI_MODE2 = 2, SPI_MODE3 = 3;
struct SPISettings {
  uint32_t hz;
  BitOrder order;
  byte mode;
  SPISettings(uint32_t freq=1000000, BitOrder bits=MSBFIRST, byte m=0)
    : hz(freq), order(bits), mode(m) {}
};

// Register-oriented SPI peripherals. One active-low chip select per device.
class SPIClass {
  struct Slot { uarc::Registers *device = nullptr; byte dummy = 0; };
  std::array<Slot,256> slots{};
  int selected = -1;
  bool command = true, reading = false;
  byte skip = 0;
 public:
  SPISettings settings;
  size_t unavailable = 0;
  void attach(byte pin, uarc::Registers &d, byte dummy = 0) { slots[pin] = {&d,dummy}; }
  void begin() {}
  void end() { selected = -1; }
  void beginTransaction(SPISettings s) { settings = s; }
  void endTransaction() { selected = -1; }
  void select(byte pin, bool high) {
    if (!slots[pin].device) return;
    if (!high) { selected = pin; command = true; }
    else if (selected == pin) selected = -1;
  }
  byte transfer(byte value) {
    auto d = selected < 0 ? nullptr : slots[selected].device;
    if (!d || !d->online) { ++unavailable; return 0xff; }
    if (command) {
      reading = (value & 0x80) != 0;
      d->cursor = value & 0x7f;
      skip = reading ? slots[selected].dummy : 0;
      command = false;
    } else if (skip) --skip;
    else if (reading) return d->get();
    else d->put(value);
    return 0;
  }
  void transfer(void *buffer, size_t n) {
    auto data = static_cast<byte *>(buffer);
    for (size_t i=0; i<n; ++i) data[i] = transfer(data[i]);
  }
};
inline SPIClass SPI;
inline const bool virtualSpiPins = [] {
  uarc::onPin = [](byte pin, bool high) { SPI.select(pin, high); };
  return true;
}();
