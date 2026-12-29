#pragma once
// Starts empty in every flight and only survives a reboot within it.
#include "Arduino.h"
#include <map>

class Preferences {
  static inline std::map<std::string, std::vector<uint8_t>> data;
  static inline const bool kept = uarc::keep(
      "preferences",
      [] {
        std::string out;
        for (const auto &[key, value] : data) {
          uarc::packText(out, key);
          uarc::packText(out, std::string(value.begin(), value.end()));
        }
        return out;
      },
      [](const std::string &in) {
        for (size_t at = 0; at < in.size();) {
          const std::string key = uarc::unpackText(in, at), value = uarc::unpackText(in, at);
          data[key].assign(value.begin(), value.end());
        }
      });
  std::string space;
  template <class T> size_t put(const char *key, T v) { return putBytes(key, &v, sizeof(T)); }
  template <class T> T get(const char *key, T v) {
    getBytes(key, &v, sizeof(T));
    return v;
  }

 public:
  bool begin(const char *name, bool = false) {
    space = std::string(name) + "/";
    return true;
  }
  void end() {}
  bool clear() {
    data.clear();
    return true;
  }
  bool isKey(const char *key) { return data.count(space + key) != 0; }
  bool remove(const char *key) { return data.erase(space + key) != 0; }
  size_t getBytesLength(const char *key) { return isKey(key) ? data[space + key].size() : 0; }
  size_t putBytes(const char *key, const void *v, size_t n) {
    auto p = static_cast<const uint8_t *>(v);
    data[space + key].assign(p, p + n);
    return n;
  }
  size_t getBytes(const char *key, void *v, size_t n) {
    if (!isKey(key) || data[space + key].size() > n) return 0;
    std::memcpy(v, data[space + key].data(), data[space + key].size());
    return data[space + key].size();
  }
  size_t putString(const char *k, const String &v) { return putBytes(k, v.c_str(), v.length() + 1); }
  String getString(const char *k, const String &v = "") {
    return isKey(k) ? String(reinterpret_cast<const char *>(data[space + k].data())) : v;
  }
  size_t putULong64(const char *k, uint64_t v) { return put(k, v); }
  uint64_t getULong64(const char *k, uint64_t v = 0) { return get(k, v); }
  size_t putULong(const char *k, uint32_t v) { return put(k, v); }
  uint32_t getULong(const char *k, uint32_t v = 0) { return get(k, v); }
  size_t putLong(const char *k, int32_t v) { return put(k, v); }
  int32_t getLong(const char *k, int32_t v = 0) { return get(k, v); }
  size_t putUShort(const char *k, uint16_t v) { return put(k, v); }
  uint16_t getUShort(const char *k, uint16_t v = 0) { return get(k, v); }
  size_t putDouble(const char *k, double v) { return put(k, v); }
  double getDouble(const char *k, double v = 0) { return get(k, v); }
  size_t putBool(const char *k, bool v) { return put(k, v); }
  bool getBool(const char *k, bool v = false) { return get(k, v); }
  size_t putUChar(const char *k, uint8_t v) { return put(k, v); }
  uint8_t getUChar(const char *k, uint8_t v = 0) { return get(k, v); }
  size_t putInt(const char *k, int32_t v) { return put(k, v); }
  int32_t getInt(const char *k, int32_t v = 0) { return get(k, v); }
  size_t putUInt(const char *k, uint32_t v) { return put(k, v); }
  uint32_t getUInt(const char *k, uint32_t v = 0) { return get(k, v); }
  size_t putFloat(const char *k, float v) { return put(k, v); }
  float getFloat(const char *k, float v = 0) { return get(k, v); }
};
