#pragma once
#include "Arduino.h"

namespace uarc {
struct Registers {
  std::array<byte, 256> reg{};
  bool online = true, sensor = true;
  byte cursor = 0;
  size_t reads = 0, writes = 0;
  virtual ~Registers() = default;
  // Shared I2C/SPI device hooks. The address pointer survives a repeated start.
  // A command-based device may replace the entire write or read operation.
  virtual byte readReg(byte address) { return reg[address]; }
  virtual void writeReg(byte address, byte value) { reg[address] = value; }
  virtual bool transmit(const byte *data, size_t n, bool /*stop*/) {
    if (n) cursor = data[0];
    for (size_t i = 1; i < n; ++i) put(data[i]);
    return true;
  }
  virtual size_t receive(byte *data, size_t n, bool /*stop*/) {
    for (size_t i = 0; i < n; ++i) data[i] = get();
    return n;
  }
  void set16be(byte offset, int16_t value) {
    reg[offset] = static_cast<uint16_t>(value) >> 8;
    reg[static_cast<byte>(offset + 1)] = value & 0xff;
  }
  void set24le(byte offset, uint32_t value) {
    for (int i = 0; i < 3; ++i) reg[static_cast<byte>(offset + i)] = value >> (8 * i);
  }
  void set16le(byte offset, int16_t value) {
    reg[offset] = value & 0xff;
    reg[static_cast<byte>(offset + 1)] = static_cast<uint16_t>(value) >> 8;
  }
  byte get() {
    ++reads;
    return readReg(cursor++);
  }
  void put(byte value) {
    ++writes;
    writeReg(cursor++, value);
  }
};

// A declarative register bank for devices with static layout. Hooks above
// handle conversion logic and side effects involving multiple addresses.
struct RegisterBank : Registers {
  std::array<byte, 256> initial{}, writable{}, clearOnRead{}, clearOnOne{};
  RegisterBank() { writable.fill(0xff); }
  void define(byte addr, byte value, byte writeMask = 0, byte readClear = 0, byte oneClear = 0) {
    initial[addr] = reg[addr] = value;
    writable[addr] = writeMask & ~oneClear;
    clearOnRead[addr] = readClear;
    clearOnOne[addr] = oneClear;
  }
  virtual void reset() {
    reg = initial;
    cursor = 0;
  }
  byte readReg(byte addr) override {
    const byte value = reg[addr];
    reg[addr] &= ~clearOnRead[addr];
    return value;
  }
  void writeReg(byte addr, byte value) override {
    const byte mask = writable[addr];
    reg[addr] = ((reg[addr] & ~mask) | (value & mask)) & ~(value & clearOnOne[addr]);
  }
  void readOnly(byte start, byte end) {
    for (int i = start; i <= end; ++i) writable[i] = 0;
  }
};

struct ConversionClock {
  uint32_t last = 0;
  bool valid = false;
  bool due(uint32_t periodUs) {
    const uint32_t elapsed = micros() - last;
    if (valid && elapsed < periodUs) return false;
    last = valid && periodUs ? micros() - elapsed % periodUs : micros();
    valid = true;
    return true;
  }
};

inline int16_t counts(float value, float scale) {
  return static_cast<int16_t>(std::lround(std::clamp(value * scale, -32768.f, 32767.f)));
}
} // namespace uarc

class TwoWire : public Stream {
#ifdef UARC_SKETCH
  static inline std::array<uarc::Registers *, 128> devices{};
#else
  std::array<uarc::Registers *, 128> devices{};
#endif
  std::array<byte, 128> tx{}, rx{};
  size_t pending = 0, next = 0, count = 0;
  int address = -1;
  bool overflow = false;
  uarc::Registers *device(int addr) {
    auto d = addr >= 0 && addr < 128 ? devices[addr] : nullptr;
    return d && d->online ? d : nullptr;
  }

 public:
  using Print::write;
  uint32_t clockHz = 100000;
  size_t nacks = 0;
#ifdef UARC_SKETCH
  TwoWire(int = 0) {}
  void setSDA(int) {}
  void setSCL(int) {}
  void setPins(int, int) {}
#endif
  void attach(byte addr, uarc::Registers &d) {
    auto &slot = devices.at(addr);
    if (slot && slot != &d) throw std::invalid_argument("Duplicate I2C device address");
    slot = &d;
  }
  void detach(byte addr) { devices.at(addr) = nullptr; }
  bool begin(int = -1, int = -1, uint32_t freq = 0) {
    if (freq) setClock(freq);
    return true;
  }
  void end() {
    address = -1;
    count = next = pending = 0;
  }
  void setClock(uint32_t hz) { clockHz = hz; }
  void beginTransmission(int addr) {
    address = addr;
    pending = 0;
    overflow = false;
  }
  size_t write(byte b) override {
    if (pending >= tx.size()) {
      overflow = true;
      return 0;
    }
    tx[pending++] = b;
    return 1;
  }
  byte endTransmission(bool stop = true) {
#ifdef UARC_SKETCH
    const auto target = device(address);
    uarc::busTime(address, pending, clockHz, target, target && target->sensor);
#endif
    auto d = device(address);
    address = -1;
    if (overflow) return 1;
    if (!d) {
      ++nacks;
      return 2;
    }
    if (!d->transmit(tx.data(), pending, stop)) {
      ++nacks;
      return 3;
    }
    return 0;
  }
  size_t requestFrom(int addr, size_t n, bool stop = true) {
    count = next = 0;
#ifdef UARC_SKETCH
    const auto target = device(addr);
    uarc::busTime(addr, n, clockHz, target, target && target->sensor);
#endif
    auto d = device(addr);
    if (!d) {
      ++nacks;
      return 0;
    }
    if (n > rx.size()) return 0;
    count = min(n, d->receive(rx.data(), n, stop));
    return count;
  }
  int available() override { return static_cast<int>(count - next); }
  int read() override { return next < count ? rx[next++] : -1; }
  int peek() override { return next < count ? rx[next] : -1; }
};
inline TwoWire Wire, Wire1;
#ifdef UARC_SKETCH
inline TwoWire Wire2;
#endif
