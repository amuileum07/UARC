#pragma once
// Winbond W25Q128 on the SPI bus: 16 MB that must be erased before it is written, and
// that ignores commands while it is busy. The times are the data sheet's typical ones.
#include "SketchCore.h"

namespace uarc {
struct SpiFlash : SpiPeripheral {
  static constexpr uint32_t SIZE = 1 << 24, SECTOR = 4096;
  std::map<uint32_t, std::string> sectors; // Those that hold anything
  uint32_t written = 0, taken = 0, unerased = 0, ignored = 0;
  uint64_t busyUntil = 0;
  bool enabled = false, asleep = false, skipped = false;
  byte op = 0;
  size_t n = 0;
  uint32_t at = 0;
  std::string page;

  bool busy() const { return nowNs() < busyUntil; }
  byte cell(uint32_t a) const {
    const auto found = sectors.find(a % SIZE / SECTOR);
    return found == sectors.end() ? 0xff : byte(found->second[a % SECTOR]);
  }
  void start() override {
    n = 0;
    at = 0;
    op = 0;
    page.clear();
    skipped = false;
  }
  byte exchange(byte b) override {
    const size_t i = n++;
    if (!i) {
      op = b;
      skipped = (busy() && op != 0x05 && op != 0x35 && op != 0x15) || (asleep && op != 0xab);
      ignored += skipped;
      return 0xff;
    }
    if (skipped) return 0xff;
    constexpr byte id[] = {0xef, 0x40, 0x18}; // Also what 0x90 and 0xAB answer in part
    switch (op) {
    case 0x9f:
      return i <= 3 ? id[i - 1] : 0;
    case 0x05:
      return byte(busy() | enabled << 1);
    case 0x90:
      return i < 4 ? 0 : i % 2 ? 0x17 : 0xef;
    case 0xab:
      return i < 4 ? 0 : 0x17;
    case 0x4b:
      return i < 5 ? 0 : byte(0xd0 + i);
    case 0x03:
    case 0x0b:
    case 0x02:
    case 0x20:
    case 0x52:
    case 0xd8:
      if (i <= 3) {
        at = at << 8 | b;
        return 0xff;
      }
      break;
    default:
      return 0;
    }
    if (op == 0x02) page += char(b);
    if (op == 0x03 || (op == 0x0b && i > 4)) {
      ++taken;
      return cell(at++);
    }
    return 0xff;
  }
  void erase(uint32_t bytes, uint64_t ms) {
    for (uint32_t a = at / bytes * bytes, end = a + bytes; a < end; a += SECTOR) sectors.erase(a % SIZE / SECTOR);
    busyUntil = nowNs() + ms * 1000000;
    enabled = false;
  }
  void finish() override {
    if (!n || skipped) return;
    if (op == 0x06) enabled = true;
    if (op == 0x04) enabled = false;
    if (op == 0xb9) asleep = true;
    if (op == 0xab) asleep = false;
    const bool changes = op == 0x02 || op == 0x20 || op == 0x52 || op == 0xd8 || op == 0xc7 || op == 0x60;
    if (!changes) return;
    if (!enabled) return void(++ignored); // Write enable must come before each one.
    if (op == 0x20 && n >= 4) erase(SECTOR, 45);
    if (op == 0x52 && n >= 4) erase(32768, 120);
    if (op == 0xd8 && n >= 4) erase(65536, 150);
    if (op == 0xc7 || op == 0x60) {
      at = 0;
      erase(SIZE, 40000);
    }
    if (op != 0x02) return;
    // A page wraps around, so only its last 256 bytes count.
    const size_t skip = page.size() > 256 ? page.size() - 256 : 0;
    for (size_t i = skip; i < page.size(); ++i) {
      const uint32_t a = (at & ~255u) | ((at + uint32_t(i)) & 255);
      std::string &sector = sectors.try_emplace(a % SIZE / SECTOR, SECTOR, char(0xff)).first->second;
      char &one = sector[a % SECTOR];
      unerased += byte(one) != 0xff;
      one = char(one & page[i]); // Writing can only clear bits.
      ++written;
    }
    busyUntil = nowNs() + 700000;
    enabled = false;
  }
  std::string save() const {
    std::string out;
    for (const auto &[index, data] : sectors) {
      out.append(reinterpret_cast<const char *>(&index), 4);
      out += data;
    }
    return out;
  }
  void load(const std::string &in) {
    for (size_t at = 0; at + 4 + SECTOR <= in.size(); at += 4 + SECTOR) {
      uint32_t index;
      std::memcpy(&index, in.data() + at, 4);
      sectors[index] = in.substr(at + 4, SECTOR);
    }
  }
};
} // namespace uarc
