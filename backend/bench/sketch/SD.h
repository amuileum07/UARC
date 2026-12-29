#pragma once
// A card in memory. Files last for one flight and never reach the PC's disk.
#include "Arduino.h"
#include <map>
#include <memory>

constexpr int BUILTIN_SDCARD = 254;
#define FILE_READ "r"
#define FILE_WRITE "w"
#define FILE_APPEND "a"

class File : public Stream {
  std::shared_ptr<std::string> data;
  size_t at = 0;
  std::string path;

 public:
  File() = default;
  File(const std::string &name, std::shared_ptr<std::string> d, bool end)
      : data(d), at(end ? d->size() : 0), path(name) {}
  explicit operator bool() const { return data != nullptr; }
  using Print::write;
  size_t write(byte b) override {
    if (!data) return 0;
    if (at < data->size()) (*data)[at] = char(b);
    else data->push_back(char(b));
    ++at;
    return 1;
  }
  int available() override { return data ? int(data->size() - at) : 0; }
  int peek() override { return available() ? byte((*data)[at]) : -1; }
  int read() override {
    const int b = peek();
    if (b >= 0) ++at;
    return b;
  }
  int read(void *out, size_t n) { return int(readBytes(static_cast<uint8_t *>(out), n)); }
  bool seek(size_t p) {
    if (!data || p > data->size()) return false;
    at = p;
    return true;
  }
  size_t position() const { return at; }
  size_t size() const { return data ? data->size() : 0; }
  const char *name() const { return path.c_str(); }
  void close() { data = nullptr; }
};

class SDClass {
  std::map<std::string, std::shared_ptr<std::string>> files;

 public:
  template <class... Args> bool begin(Args &&...) { return true; }
  void end() {}
  bool exists(const char *p) { return files.count(p) != 0; }
  bool exists(const String &p) { return exists(p.c_str()); }
  bool remove(const char *p) { return files.erase(p) != 0; }
  bool remove(const String &p) { return remove(p.c_str()); }
  bool mkdir(const char *) { return true; }
  uint64_t cardSize() { return 1ull << 30; }
  // Teensy and Uno append on FILE_WRITE while ESP32 truncates. Keep the data.
  File open(const char *p, const char *mode = FILE_READ, bool = false) {
    if (*mode == 'r' && !exists(p)) return {};
    auto &file = files[p];
    if (!file) file = std::make_shared<std::string>();
    return File(p, file, *mode != 'r');
  }
  File open(const String &p, const char *mode = FILE_READ, bool make = false) {
    return open(p.c_str(), mode, make);
  }
};
inline SDClass SD;
