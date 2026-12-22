#pragma once
#include "Arduino.h"

namespace uarc {
struct Registers {
  std::array<byte,256> reg{};
  bool online = true;
  byte cursor = 0;
  size_t reads = 0, writes = 0;
  void set16be(byte offset, int16_t value) {
    reg[offset] = static_cast<uint16_t>(value) >> 8;
    reg[static_cast<byte>(offset + 1)] = value & 0xff;
  }
  void set24le(byte offset, uint32_t value) {
    for (int i=0; i<3; ++i) reg[static_cast<byte>(offset + i)] = value >> (8*i);
  }
  byte get() { ++reads; return reg[cursor++]; }
  void put(byte value) { ++writes; reg[cursor++] = value; }
};
}  // namespace uarc

class TwoWire : public Stream {
  std::array<uarc::Registers *,128> devices{};
  std::array<byte,128> tx{}, rx{};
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
  void attach(byte addr, uarc::Registers &d) { devices.at(addr) = &d; }
  void detach(byte addr) { devices.at(addr) = nullptr; }
  bool begin(int = -1, int = -1, uint32_t freq = 0) {
    if (freq) setClock(freq);
    return true;
  }
  void end() { address = -1; count = next = pending = 0; }
  void setClock(uint32_t hz) { clockHz = hz; }
  void beginTransmission(int addr) { address = addr; pending = 0; overflow = false; }
  size_t write(byte b) override {
    if (pending >= tx.size()) { overflow = true; return 0; }
    tx[pending++] = b;
    return 1;
  }
  byte endTransmission(bool = true) {
    auto d = device(address);
    address = -1;
    if (overflow) return 1;
    if (!d) { ++nacks; return 2; }
    if (pending) d->cursor = tx[0];
    for (size_t i=1; i<pending; ++i) d->put(tx[i]);
    return 0;
  }
  size_t requestFrom(int addr, size_t n, bool = true) {
    count = next = 0;
    auto d = device(addr);
    if (!d) { ++nacks; return 0; }
    if (n > rx.size()) return 0;
    while (count < n) rx[count++] = d->get();
    return count;
  }
  int available() override { return static_cast<int>(count - next); }
  int read() override { return next < count ? rx[next++] : -1; }
  int peek() override { return next < count ? rx[next] : -1; }
};
inline TwoWire Wire, Wire1;
