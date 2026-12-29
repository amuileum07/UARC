#pragma once
// Starts erased in every flight and only survives a reboot within it.
#include "Arduino.h"

struct EEPROMClass {
  std::vector<uint8_t> data = std::vector<uint8_t>(4284, 0xff);
  bool begin(size_t = 0) { return true; }
  bool commit() { return true; }
  void end() {}
  int length() { return int(data.size()); }
  uint8_t read(int i) { return i >= 0 && i < length() ? data[i] : 0xff; }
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
    "eeprom", [] { return std::string(EEPROM.data.begin(), EEPROM.data.end()); },
    [](const std::string &in) { EEPROM.data.assign(in.begin(), in.end()); });
}
