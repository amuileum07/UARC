#pragma once
#include "SPI.h"
#include <vector>

namespace uarc {
// PC packet interface. The harness explicitly completes a transmission or
// delivers a packet. It never opens a socket, serial port or RF device.
struct PacketRadio : SpiPeripheral {
  using Packet = std::vector<byte>;
  std::array<byte, 256> fifo{};
  virtual bool irq() const = 0;
  virtual void reset() = 0;
  virtual Packet complete() = 0;
  virtual bool inject(const Packet &data, bool badCrc = false) = 0;
  Packet take(byte base, byte n) const {
    Packet p;
    for (int i = 0; i < n; ++i) p.push_back(fifo[byte(base + i)]);
    return p;
  }
  void load(byte base, const Packet &data) {
    for (byte b : data) fifo[base++] = b;
  }
};

struct Sx1276 : PacketRadio {
  std::array<byte, 128> reg{};
  byte address = 0;
  bool command = true, writing = false;
  Sx1276() { reset(); }
  void reset() override {
    reg = {};
    fifo = {};
    reg[0x01] = 1;
    reg[0x0e] = 0x80;
    reg[0x42] = 0x12;
  }
  void start() override { command = true; }
  void finish() override {}
  byte exchange(byte b) override {
    if (command) {
      address = b & 127;
      writing = b & 0x80;
      command = false;
      return 0;
    }
    if (!address) {
      byte &cell = fifo[reg[0x0d]++];
      if (writing) cell = b;
      return writing ? 0 : cell;
    }
    byte a = address;
    address = (a + 1) & 127;
    if (!writing) return reg[a];
    if (a == 0x12)
      reg[a] &= ~b; // RegIrqFlags clears on written ones
    else if (a != 0x42 && a != 0x10 && a != 0x13 && a != 0x1c)
      reg[a] = b;
    return 0;
  }
  bool irq() const override {
    constexpr byte dio0[] = {0x40, 8, 4, 0};
    return reg[0x12] & ~reg[0x11] & dio0[reg[0x40] >> 6];
  }
  Packet complete() override {
    if ((reg[1] & 0x87) != 0x83) return {};
    reg[0x12] |= 8;
    reg[1] = (reg[1] & 0xf8) | 1;
    return take(reg[0x0e], reg[0x22]);
  }
  bool inject(const Packet &data, bool badCrc = false) override {
    const byte mode = reg[1] & 0x87;
    if ((mode != 0x85 && mode != 0x86) || data.empty() || data.size() > 255 || (reg[0x12] & 0x40))
      return false;
    load(reg[0x0f], data);
    reg[0x10] = reg[0x0f];
    reg[0x13] = byte(data.size());
    reg[0x1c] |= 0x40;
    reg[0x12] |= badCrc ? 0x70 : 0x50;
    if (mode == 0x86) reg[1] = (reg[1] & 0xf8) | 1;
    return true;
  }
};

struct Sx1262 : PacketRadio {
  // Commands are delimited by NSS. Read commands include a status byte
  // before the reply, register addresses are 16-bit big endian.
  std::array<byte, 65536> reg{};
  std::array<byte, 260> cmd{};
  size_t n = 0;
  byte txBase = 0, rxBase = 0, txLen = 0, rxLen = 0, packetType = 0;
  uint16_t flags = 0, mask = 0, dio1 = 0;
  enum Mode : byte { Sleep = 0, Standby = 2, Rx = 5, Tx = 6 } mode = Standby;
  Sx1262() { reset(); }
  void reset() override {
    reg = {};
    fifo = {};
    // RadioLib's SX1262 uses this shared silicon version string.
    std::memcpy(reg.data() + 0x320, "SX1261", 6);
    txBase = rxBase = txLen = rxLen = packetType = 0;
    flags = mask = dio1 = 0;
    mode = Standby;
    n = 0;
  }
  uint16_t word(size_t pos) const { return (cmd[pos] << 8) | cmd[pos + 1]; }
  void start() override { n = 0; }
  byte exchange(byte b) override {
    if (n >= cmd.size()) {
      n = cmd.size() + 1;
      return 0xff;
    }
    const size_t i = n++;
    cmd[i] = b;
    if (i == 0) return 0;
    const byte status = (mode << 4) | 4;
    if (i == 1) return status;
    switch (cmd[0]) {
    case 0x1d:
      return i < 4 ? status : reg[uint16_t(word(1) + i - 4)];
    case 0x1e:
      return i < 3 ? status : fifo[byte(cmd[1] + i - 3)];
    case 0x11:
      return packetType;
    case 0x12:
      return i == 2 ? flags >> 8 : byte(flags);
    case 0x13:
      return i == 2 ? rxLen : rxBase;
    case 0x14:
    case 0x17:
      return 0; // neutral signal values and no device errors
    default:
      return status;
    }
  }
  void finish() override {
    if (n < 2 || n > cmd.size()) return;
    switch (cmd[0]) {
    case 0x0d:
      for (size_t i = 3; i < n; ++i) {
        auto addr = uint16_t(word(1) + i - 3);
        if (addr < 0x320 || addr >= 0x330) reg[addr] = cmd[i];
      }
      break;
    case 0x0e:
      for (size_t i = 2; i < n; ++i) fifo[byte(cmd[1] + i - 2)] = cmd[i];
      break;
    case 0x8a:
      packetType = cmd[1];
      break;
    case 0x8c:
      if (n == 7 && packetType == 1) txLen = cmd[4];
      break;
    case 0x8f:
      if (n == 3) {
        txBase = cmd[1];
        rxBase = cmd[2];
      }
      break;
    case 0x08:
      if (n == 9) {
        mask = word(1);
        dio1 = word(3);
      }
      break;
    case 0x02:
      if (n == 3) flags &= ~word(1);
      break;
    case 0x84:
      mode = Sleep;
      break;
    case 0x80:
      mode = Standby;
      break;
    case 0x83:
      if (n == 4 && packetType == 1) mode = Tx;
      break;
    case 0x82:
      if (n == 4 && packetType == 1) mode = Rx;
      break;
    }
  }
  bool irq() const override { return flags & dio1; }
  Packet complete() override {
    if (mode != Tx) return {};
    flags |= 1 & mask;
    mode = Standby;
    return take(txBase, txLen);
  }
  bool inject(const Packet &data, bool badCrc = false) override {
    if (mode != Rx || data.empty() || data.size() > 255 || (flags & 2)) return false;
    load(rxBase, data);
    rxLen = byte(data.size());
    flags |= (badCrc ? 0x52 : 0x12) & mask;
    return true;
  }
};
} // namespace uarc
