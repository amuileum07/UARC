#pragma once
#include "Wire.h"

enum BitOrder { LSBFIRST, MSBFIRST };
constexpr byte SPI_MODE0 = 0, SPI_MODE1 = 1, SPI_MODE2 = 2, SPI_MODE3 = 3;
struct SPISettings {
  uint32_t hz;
  BitOrder order;
  byte mode;
  // Boards disagree on the type of the bit order, so any number will do.
  SPISettings(uint32_t freq = 1000000, int bits = MSBFIRST, byte m = 0)
      : hz(freq), order(BitOrder(bits)), mode(m) {}
};

namespace uarc {
struct SpiPeripheral {
  virtual ~SpiPeripheral() = default;
  virtual void start() = 0;
  virtual byte exchange(byte out) = 0;
  virtual void finish() = 0;
};
struct SpiSlot {
  Registers *device = nullptr;
  byte dummy = 0;
  SpiPeripheral *peripheral = nullptr;
  byte page = 0; // Bosch's older barometers drop the top bit of an address.
};
} // namespace uarc

// A sketch may create bus objects of its own. All of them reach the same devices.
#ifdef UARC_SKETCH
#define UARC_BUS static inline
#else
#define UARC_BUS
#endif

// One active-low chip select per device. Command devices process a complete
// transaction, including any status bytes, rather than assuming an address bit.
class SPIClass {
  UARC_BUS std::array<uarc::SpiSlot, 256> slots{};
  UARC_BUS int selected = -1;
  UARC_BUS bool command = true, reading = false;
  UARC_BUS byte skip = 0;

 public:
  SPISettings settings;
  size_t unavailable = 0;
  void attach(byte pin, uarc::Registers &d, byte dummy = 0, byte page = 0) {
    if (slots[pin].peripheral || (slots[pin].device && slots[pin].device != &d))
      throw std::invalid_argument("Duplicate SPI chip select");
    slots[pin] = {&d, dummy, nullptr, page};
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
#ifdef UARC_SKETCH
  explicit SPIClass(int = 0) {}
  template <class... Pins> void begin(Pins...) {}
  template <class Pin> void setMOSI(Pin) {}
  template <class Pin> void setMISO(Pin) {}
  template <class Pin> void setSCK(Pin) {}
  void setFrequency(uint32_t) {}
  void setHwCs(bool) {}
  void transferBytes(const byte *out, byte *in, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) {
      const byte b = transfer(out ? out[i] : byte(0xff));
      if (in) in[i] = b;
    }
  }
  void writeBytes(const byte *out, uint32_t n) { transferBytes(out, nullptr, n); }
  uint16_t transfer16(uint16_t value) {
    const byte high = transfer(byte(value >> 8));
    return uint16_t(high << 8 | transfer(byte(value)));
  }
  uint32_t transfer32(uint32_t value) {
    const uint32_t high = transfer16(uint16_t(value >> 16));
    return high << 16 | transfer16(uint16_t(value));
  }
  void write(byte value) { transfer(value); }
  void write16(uint16_t value) { transfer16(value); }
  void write32(uint32_t value) { transfer32(value); }
  void transfer(const void *out, void *in, size_t n) {
    transferBytes(static_cast<const byte *>(out), static_cast<byte *>(in), uint32_t(n));
  }
  void setDataMode(int) {}
  void setBitOrder(int) {}
  void setClockDivider(uint32_t) {}
  void usingInterrupt(int) {}
  // The chip select belongs to the sketch, so the end of a transaction leaves it alone.
  void end() {}
  void beginTransaction(SPISettings s) { settings = s; }
  void endTransaction() {}
#else
  void begin() {}
  void end() { endTransaction(); }
  void beginTransaction(SPISettings s) { settings = s; }
  void endTransaction() {
    if (selected >= 0) select(selected, true);
  }
#endif
  void select(byte pin, bool high) {
    const auto &slot = slots[pin];
    if (!slot.device && !slot.peripheral) return;
    if (!high && selected != pin) {
#ifndef UARC_SKETCH // Two chips may be on two buses there. The last one selected answers.
      if (selected != -1) throw std::logic_error("Overlapping SPI chip selects");
#endif
      selected = pin;
      command = true;
#ifdef UARC_SKETCH
      uarc::busHeld = true;
#endif
      if (slot.peripheral) slot.peripheral->start();
    } else if (high && selected == pin) {
      selected = -1;
#ifdef UARC_SKETCH
      if (slot.device && !command && reading) uarc::busReads += slot.device->sensor;
      if (slot.peripheral) slot.peripheral->finish();
      uarc::busHeld = false;
      uarc::checkRadioEdges(); // An interrupt never cuts a transfer in two.
#else
      if (slot.peripheral) slot.peripheral->finish();
#endif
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
      d->cursor = byte((value & 0x7f) | slots[selected].page);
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
#if defined(UARC_SKETCH) && !defined(ESP32)
inline SPIClass SPI1, SPI2;
#endif
inline const bool virtualSpiPins = [] {
  uarc::onPin = [](byte pin, bool high) { SPI.select(pin, high); };
  return true;
}();
