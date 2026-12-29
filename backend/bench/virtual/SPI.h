#pragma once
#include "Wire.h"

enum BitOrder { LSBFIRST, MSBFIRST };
constexpr byte SPI_MODE0 = 0, SPI_MODE1 = 1, SPI_MODE2 = 2, SPI_MODE3 = 3;
struct SPISettings {
  uint32_t hz;
  BitOrder order;
  byte mode;
  SPISettings(uint32_t freq = 1000000, BitOrder bits = MSBFIRST, byte m = 0)
      : hz(freq), order(bits), mode(m) {}
};

namespace uarc {
struct SpiPeripheral {
  virtual ~SpiPeripheral() = default;
  virtual void start() = 0;
  virtual byte exchange(byte out) = 0;
  virtual void finish() = 0;
};
} // namespace uarc

// One active-low chip select per device. Command devices process a complete
// transaction, including any status bytes, rather than assuming an address bit.
class SPIClass {
  struct Slot {
    uarc::Registers *device = nullptr;
    byte dummy = 0;
    uarc::SpiPeripheral *peripheral = nullptr;
  };
  std::array<Slot, 256> slots{};
  int selected = -1;
  bool command = true, reading = false;
  byte skip = 0;

 public:
  SPISettings settings;
  size_t unavailable = 0;
  void attach(byte pin, uarc::Registers &d, byte dummy = 0) {
    if (slots[pin].peripheral || (slots[pin].device && slots[pin].device != &d))
      throw std::invalid_argument("Duplicate SPI chip select");
    slots[pin] = {&d, dummy};
  }
  void attach(byte pin, uarc::SpiPeripheral &d) {
    if (slots[pin].device || (slots[pin].peripheral && slots[pin].peripheral != &d))
      throw std::invalid_argument("Duplicate SPI chip select");
    slots[pin] = {nullptr, 0, &d};
  }
  void detach(byte pin) {
    select(pin, true);
    slots[pin] = {};
  }
  void begin() {}
  void end() { endTransaction(); }
  void beginTransaction(SPISettings s) { settings = s; }
  void endTransaction() {
    if (selected >= 0) select(selected, true);
  }
  void select(byte pin, bool high) {
    const auto &slot = slots[pin];
    if (!slot.device && !slot.peripheral) return;
    if (!high && selected != pin) {
      if (selected != -1) throw std::logic_error("Overlapping SPI chip selects");
      selected = pin;
      command = true;
      if (slot.peripheral) slot.peripheral->start();
    } else if (high && selected == pin) {
      selected = -1;
      if (slot.peripheral) slot.peripheral->finish();
    }
  }
  byte transfer(byte value) {
#ifdef UARC_SKETCH
    uarc::spend(1);
#endif
    if (selected >= 0 && slots[selected].peripheral)
      return slots[selected].peripheral->exchange(value);
    auto d = selected < 0 ? nullptr : slots[selected].device;
    if (!d || !d->online) {
      ++unavailable;
      return 0xff;
    }
    if (command) {
      reading = (value & 0x80) != 0;
      d->cursor = value & 0x7f;
      skip = reading ? slots[selected].dummy : 0;
      command = false;
    } else if (skip)
      --skip;
    else if (reading)
      return d->get();
    else
      d->put(value);
    return 0;
  }
  void transfer(void *buffer, size_t n) {
    auto data = static_cast<byte *>(buffer);
    for (size_t i = 0; i < n; ++i) data[i] = transfer(data[i]);
  }
};
inline SPIClass SPI;
inline const bool virtualSpiPins = [] {
  uarc::onPin = [](byte pin, bool high) { SPI.select(pin, high); };
  return true;
}();
