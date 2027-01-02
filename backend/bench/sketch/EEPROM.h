#pragma once
// Starts erased in every flight and only survives a reboot within it.
#include "Arduino.h"

// ESP32 and RP2040 have no EEPROM. Their libraries change a copy in RAM, which
// begin() reads from the flash and only commit() writes back.
struct EEPROMClass {
#if defined(ARDUINO_TEENSY41)
  static constexpr size_t SIZE = 4284;
#elif defined(ARDUINO_TEENSY40)
  static constexpr size_t SIZE = 1080;
#else
  static constexpr size_t SIZE = 4096;
#endif
  std::vector<uint8_t> flash = std::vector<uint8_t>(SIZE, 0xff);
#if defined(ARDUINO_TEENSY41) || defined(ARDUINO_TEENSY40)
  std::vector<uint8_t> &data = flash;
  bool begin(size_t = 0) { return true; }
  bool commit() { return true; }
  void end() {}
#else
  std::vector<uint8_t> data;
  bool begin(size_t size) {
    if (!size || size > SIZE) return false;
    data.assign(flash.begin(), flash.begin() + long(size));
    return true;
  }
  bool commit() {
    if (data.empty()) return false;
    std::copy(data.begin(), data.end(), flash.begin());
    return true;
  }
  bool end() {
    const bool saved = commit();
    data.clear();
    return saved;
  }
#endif
  int length() { return int(data.size()); }
  uint8_t read(int i) { return i >= 0 && i < length() ? data[i] : 0; }
  void write(int i, uint8_t v) {
    if (i >= 0 && i < length()) data[i] = v;
  }
  void update(int i, uint8_t v) { write(i, v); }
  template <class T> T &get(int i, T &v) {
    if (i >= 0 && size_t(i) + sizeof(T) <= data.size()) std::memcpy(&v, &data[i], sizeof(T));
    return v;
  }
  template <class T> const T &put(int i, const T &v) {
    if (i >= 0 && size_t(i) + sizeof(T) <= data.size()) std::memcpy(&data[i], &v, sizeof(T));
    return v;
  }
};
inline EEPROMClass EEPROM;
namespace uarc {
inline const bool eepromKept = keep(
    "eeprom", [] { return std::string(EEPROM.flash.begin(), EEPROM.flash.end()); },
    [](const std::string &in) { EEPROM.flash.assign(in.begin(), in.end()); });
}
