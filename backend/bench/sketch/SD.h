#pragma once
// A card in memory. Files last for one flight and never reach the PC's disk.
#include "Arduino.h"
#include <map>
#include <memory>

constexpr int BUILTIN_SDCARD = 254;
#define FILE_READ "r"
#define FILE_WRITE "w"
#define FILE_APPEND "a"
enum sdcard_type_t { CARD_NONE, CARD_MMC, CARD_SD, CARD_SDHC, CARD_UNKNOWN };

class File : public Stream {
  using Files = std::map<std::string, std::shared_ptr<std::string>>;
  std::shared_ptr<std::string> data;
  size_t at = 0;
  std::string full;
  const Files *folder = nullptr; // Set for a folder only.
  std::vector<std::string> left;

 public:
  File() = default;
  File(const std::string &name, std::shared_ptr<std::string> d, bool end)
      : data(d), at(end ? d->size() : 0), full(name) {}
  // The files right below a folder. Folders inside it are left out.
  File(const std::string &name, const Files &files) : full(name), folder(&files) {
    const std::string start = name.back() == '/' ? name : name + "/";
    for (const auto &[path, _] : files)
      if (path.rfind(start, 0) == 0 && path.find('/', start.size()) == std::string::npos)
        left.push_back(path);
  }
  explicit operator bool() const { return data || folder; }
  bool isDirectory() const { return folder != nullptr; }
  File openNextFile(const char * = FILE_READ) {
    if (left.empty()) return {};
    const std::string next = left.front();
    left.erase(left.begin());
    return File(next, folder->at(next), false);
  }
  long getLastWrite() { return 0; }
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
  const char *path() const { return full.c_str(); }
  const char *name() const { return full.c_str() + full.rfind('/') + 1; }
  void close() {
    data = nullptr;
    folder = nullptr;
  }
};

class SDClass {
  std::map<std::string, std::shared_ptr<std::string>> files;

 public:
  // Each card or flash area keeps its files through a reboot.
  explicit SDClass(const char *name = "sd") {
    uarc::keep(
        name,
        [this] {
          std::string out;
          for (const auto &[path, data] : files) {
            uarc::packText(out, path);
            uarc::packText(out, *data);
          }
          return out;
        },
        [this](const std::string &in) {
          for (size_t at = 0; at < in.size();) {
            const std::string path = uarc::unpackText(in, at);
            files[path] = std::make_shared<std::string>(uarc::unpackText(in, at));
          }
        });
  }
  template <class... Args> bool begin(Args &&...) { return true; }
  void end() {}
  bool exists(const char *p) { return files.count(p) != 0; }
  bool exists(const String &p) { return exists(p.c_str()); }
  bool remove(const char *p) { return files.erase(p) != 0; }
  bool remove(const String &p) { return remove(p.c_str()); }
  bool mkdir(const char *) { return true; }
  bool mkdir(const String &) { return true; }
  bool rmdir(const char *) { return true; }
  bool rename(const char *from, const char *to) {
    if (!exists(from)) return false;
    files[to] = files[from];
    return remove(from);
  }
  bool format() {
    files.clear();
    return true;
  }
  sdcard_type_t cardType() { return CARD_SDHC; }
  uint64_t totalBytes() { return cardSize(); }
  uint64_t usedBytes() {
    uint64_t n = 0;
    for (const auto &[_, data] : files) n += data->size();
    return n;
  }
  uint64_t cardSize() { return 1ull << 30; }
  // Teensy and Uno append on FILE_WRITE while ESP32 truncates. Keep the data.
  File open(const char *p, const char *mode = FILE_READ, bool = false) {
    if (*mode == 'r' && !exists(p)) {
      const std::string start = std::string(p) == "/" ? "/" : std::string(p) + "/";
      for (const auto &[path, _] : files)
        if (path.rfind(start, 0) == 0) return File(p, files);
      return std::string(p) == "/" ? File(p, files) : File();
    }
    auto &file = files[p];
    if (!file) file = std::make_shared<std::string>();
    return File(p, file, *mode != 'r');
  }
  File open(const String &p, const char *mode = FILE_READ, bool make = false) {
    return open(p.c_str(), mode, make);
  }
};
inline SDClass SD;
