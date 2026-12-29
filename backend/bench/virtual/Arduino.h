#pragma once
#if !defined(UARC_OFFLINE) || \
    (!defined(UARC_SKETCH) && (defined(ARDUINO) || FLIGHT_PHYSICAL_DEPLOY_OUTPUT))
#error "Use this virtual Arduino API in the PC-only bench."
#endif
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <type_traits>

using byte = uint8_t;
using boolean = bool;
using std::max;
using std::min;
constexpr int LOW = 0, HIGH = 1, INPUT = 0, OUTPUT = 3, INPUT_PULLUP = 2;
constexpr int DEC = 10, HEX = 16, BIN = 2;
constexpr double PI = 3.14159265358979323846;
constexpr double DEG_TO_RAD = PI / 180, RAD_TO_DEG = 180 / PI;
#define F(s) (s)

namespace uarc {
inline uint32_t nowUs = 0;
inline std::array<uint8_t, 256> levels{};
inline std::array<uint8_t, 256> modes{};
using PinListener = void (*)(uint8_t, bool);
inline PinListener onPin = nullptr;
} // namespace uarc

#ifdef UARC_SKETCH
// A whole sketch shares the clock with the simulated flight. See bench/sketch.
#include "SketchCore.h"
#else
inline uint32_t micros() { return uarc::nowUs; }
inline uint32_t millis() { return micros() / 1000; }
// Only the driver clock advances here. Each new sample resynchronizes it.
inline void delayMicroseconds(uint32_t n) { uarc::nowUs += n; }
inline void delay(uint32_t n) { delayMicroseconds(n * 1000); }
inline void pinMode(uint8_t pin, int mode) { uarc::modes[pin] = mode; }
inline void digitalWrite(uint8_t pin, int level) {
  uarc::levels[pin] = level != 0;
  if (uarc::onPin) uarc::onPin(pin, level != 0);
}
inline int digitalRead(uint8_t pin) { return uarc::levels[pin]; }
#endif

class Print {
 public:
  virtual ~Print() = default;
  virtual size_t write(uint8_t b) = 0;
  virtual size_t write(const uint8_t *buf, size_t n) {
    size_t i = 0;
    while (i < n && write(buf[i])) ++i;
    return i;
  }
  size_t write(const char *s) { return write(reinterpret_cast<const byte *>(s), strlen(s)); }
  // A plain number is one byte. Without this, write(0) could also mean a null text.
  template <class T, std::enable_if_t<std::is_integral_v<T>, int> = 0> size_t write(T value) {
    return write(static_cast<uint8_t>(value));
  }
  template <class... Args> size_t printf(const char *format, Args... args) {
    char buf[256];
    const int n = std::snprintf(buf, sizeof(buf), format, args...);
    if (n < 0) return 0;
    if (size_t(n) >= sizeof(buf)) { // Such as a web page
      std::string text(size_t(n) + 1, 0);
      std::snprintf(&text[0], text.size(), format, args...);
      return write(reinterpret_cast<const byte *>(text.data()), size_t(n));
    }
    return write(reinterpret_cast<const byte *>(buf), size_t(n));
  }
  template <class T> size_t print(T value, int format = std::is_floating_point_v<T> ? 2 : DEC) {
    std::ostringstream out;
    if constexpr (std::is_floating_point_v<T>) {
      out << std::fixed << std::setprecision(std::clamp(format, 0, 12)) << value;
    } else if constexpr (std::is_integral_v<T> && !std::is_same_v<T, char>) {
      if (format == HEX) out << std::hex << std::uppercase;
      if (format == BIN) {
        uint64_t v = static_cast<uint64_t>(value);
        std::string bits;
        do {
          bits.insert(bits.begin(), '0' + (v & 1));
        } while (v >>= 1);
        return write(bits.c_str());
      }
      out << +value;
    } else
      out << value;
    return write(out.str().c_str());
  }
  size_t println() { return write("\r\n"); }
  template <class T, class... Args> size_t println(T value, Args... args) {
    return print(value, args...) + println();
  }
};

class Stream : public Print {
 public:
  virtual int available() = 0;
  virtual int read() = 0;
  virtual int peek() = 0;
  virtual void flush() {}
#ifdef UARC_SKETCH
#include "SketchStream.inc"
#else
  size_t readBytes(uint8_t *dest, size_t count) {
    size_t i = 0;
    while (i < count && available()) dest[i++] = read();
    return i;
  }
#endif
};

// Two independent bounded byte FIFOs. No console or operating-system ports.
class HardwareSerial : public Stream {
  static constexpr size_t capacity = 4096;
  std::deque<byte> rx, tx;

 public:
  uint32_t baud = 0;
  using Print::write;
#ifdef UARC_SKETCH
#include "SketchSerial.inc"
#else
  void begin(uint32_t rate, int = 0, int = -1, int = -1) { baud = rate; }
  void end() {
    baud = 0;
    rx.clear();
    tx.clear();
  }
  explicit operator bool() const { return baud != 0; }
  int available() override { return static_cast<int>(rx.size()); }
  int availableForWrite() const { return static_cast<int>(capacity - tx.size()); }
  bool pendingWrite() const { return !tx.empty(); }
  int peek() override { return rx.empty() ? -1 : rx.front(); }
  int read() override {
    const int b = peek();
    if (b >= 0) rx.pop_front();
    return b;
  }
  size_t write(byte b) override {
    if (!baud || tx.size() == capacity) return 0;
    tx.push_back(b);
    return 1;
  }
#endif
  size_t inject(const byte *buf, size_t count) {
    if (!baud) return 0;
    const size_t n = min(count, capacity - rx.size());
    rx.insert(rx.end(), buf, buf + n);
    return n;
  }
  bool injectFrame(const byte *buf, size_t count) {
    if (!baud || count > capacity - rx.size()) return false;
    return inject(buf, count) == count;
  }
  size_t drain(byte *dest, size_t count) {
    size_t i = 0;
    while (i < count && !tx.empty()) {
      dest[i++] = tx.front();
      tx.pop_front();
    }
    return i;
  }
};
#ifndef UARC_SKETCH
inline HardwareSerial Serial, Serial1, Serial2;
#else
inline HardwareSerial Serial(0), Serial1(1), Serial2(2);
#include "SketchApi.h"
#endif
