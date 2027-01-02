#pragma once
// Arduino, Teensy and ESP32 names that need no hardware of their own.
inline HardwareSerial Serial3(3), Serial4(4), Serial5(5), Serial6(6), Serial7(7), Serial8(8);
using usb_serial_class = HardwareSerial;
// Text that F() marks has a type of its own, as on the board.
class __FlashStringHelper;
#undef F
#define F(s) (reinterpret_cast<const __FlashStringHelper *>(s))
inline std::ostream &operator<<(std::ostream &out, const __FlashStringHelper *s) {
  return out << reinterpret_cast<const char *>(s);
}
struct Printable {
  virtual ~Printable() = default;
  virtual size_t printTo(Print &) const = 0;
};
using word = uint16_t;

#define PROGMEM
#define PGM_P const char *
#define PGM_VOID_P const void *
#define FASTRUN
#define FLASHMEM
#define DMAMEM
#define EXTMEM
#define IRAM_ATTR
#define ICACHE_RAM_ATTR
#define DRAM_ATTR
#define RTC_DATA_ATTR
#define PSTR(s) (s)
#define FPSTR(s) (reinterpret_cast<const __FlashStringHelper *>(s))
#define snprintf_P snprintf
#define sprintf_P sprintf
#define strcpy_P strcpy
#define strncpy_P strncpy
#define strcmp_P strcmp
#define strlen_P strlen
#define memcpy_P memcpy
#define pgm_read_byte(p) (*reinterpret_cast<const uint8_t *>(p))
#define pgm_read_word(p) (*reinterpret_cast<const uint16_t *>(p))
#define pgm_read_dword(p) (*reinterpret_cast<const uint32_t *>(p))
#define pgm_read_float(p) (*reinterpret_cast<const float *>(p))
#define bitRead(v, b) (((v) >> (b)) & 1)
#define bitSet(v, b) ((v) |= (1UL << (b)))
#define bitClear(v, b) ((v) &= ~(1UL << (b)))
#define bitWrite(v, b, x) ((x) ? bitSet(v, b) : bitClear(v, b))
#define bit(b) (1UL << (b))
#define lowByte(w) ((uint8_t)((w) & 0xff))
#define highByte(w) ((uint8_t)((w) >> 8))
constexpr int SERIAL_8N1 = 0, SERIAL_8E1 = 1, SERIAL_8O1 = 2, OCT = 8;
constexpr double HALF_PI = PI / 2, TWO_PI = PI * 2;

using std::abs;
using std::isfinite;
using std::isinf;
using std::isnan;
template <class A, class B> auto min(A a, B b) { return a < b ? a : b; }
template <class A, class B> auto max(A a, B b) { return a > b ? a : b; }
template <class T, class L, class H> auto constrain(T v, L low, H high) {
  return v < low ? std::common_type_t<T, L, H>(low)
                 : v > high ? std::common_type_t<T, L, H>(high) : std::common_type_t<T, L, H>(v);
}
template <class T> auto sq(T v) { return v * v; }
inline double radians(double v) { return v * DEG_TO_RAD; }
inline double degrees(double v) { return v * RAD_TO_DEG; }
inline long map(long v, long a, long b, long c, long d) {
  return a == b ? c : (v - a) * (d - c) / (b - a) + c;
}
namespace uarc {
inline uint32_t randomState = 1;
}
inline void randomSeed(uint32_t seed) { uarc::randomState = seed ? seed : 1; }
inline long random(long low, long high) {
  uarc::randomState = uarc::randomState * 1664525u + 1013904223u;
  return high > low ? low + long((uarc::randomState >> 8) % uint32_t(high - low)) : low;
}
inline long random(long high) { return random(0, high); }
inline char *dtostrf(double v, int width, unsigned digits, char *out) {
  std::sprintf(out, "%*.*f", width, int(digits), v);
  return out;
}

#if defined(ARDUINO_ESP32_DEV)
constexpr uint8_t A0 = 36, A3 = 39, A4 = 32, A5 = 33, A6 = 34, A7 = 35, A10 = 4, A11 = 0, A12 = 2,
                  A13 = 15, A14 = 13, A15 = 12, A16 = 14, A17 = 27, A18 = 25, A19 = 26;
#elif defined(ARDUINO_ESP32S3_DEV)
constexpr uint8_t A0 = 1, A1 = 2, A2 = 3, A3 = 4, A4 = 5, A5 = 6, A6 = 7, A7 = 8, A8 = 9, A9 = 10,
                  A10 = 11, A11 = 12, A12 = 13, A13 = 14, A14 = 15, A15 = 16, A16 = 17, A17 = 18,
                  A18 = 19, A19 = 20;
#elif defined(ARDUINO_RASPBERRY_PI_PICO)
constexpr uint8_t A0 = 26, A1 = 27, A2 = 28, A3 = 29;
#else
constexpr uint8_t A0 = 14, A1 = 15, A2 = 16, A3 = 17, A4 = 18, A5 = 19, A6 = 20, A7 = 21,
                  A8 = 22, A9 = 23, A10 = 24, A11 = 25, A12 = 26, A13 = 27, A14 = 38,
                  A15 = 39, A16 = 40, A17 = 41;
#endif
// Default pins of each board package. The plain ESP32 board has no LED of its own.
#if defined(ARDUINO_ESP32_DEV)
constexpr uint8_t LED_BUILTIN = 2, SS = 5, MOSI = 23, MISO = 19, SCK = 18;
#elif defined(ARDUINO_ESP32S3_DEV)
constexpr uint8_t LED_BUILTIN = 97, SS = 10, MOSI = 11, MISO = 13, SCK = 12;
#elif defined(ARDUINO_RASPBERRY_PI_PICO)
constexpr uint8_t LED_BUILTIN = 25, SS = 17, MOSI = 19, MISO = 16, SCK = 18;
#else
constexpr uint8_t LED_BUILTIN = 13, SS = 10, MOSI = 11, MISO = 12, SCK = 13;
#endif
namespace uarc {
constexpr double ADC_VOLTS = 3.3;
#if defined(ARDUINO_ESP32_DEV) || defined(ARDUINO_ESP32S3_DEV)
inline int analogBits = 12;
#else
inline int analogBits = 10;
#endif
inline uint32_t batteryReads = 0;
// Only the battery pins have a voltage. Every other input stays at half scale.
inline double analogVolts(int pin) {
  spend(10);
#if defined(ARDUINO_TEENSY41) || defined(ARDUINO_TEENSY40)
  if (pin < 14) pin += 14; // Teensy also takes the channel number.
#endif
  const auto &pins = sketch.battery;
  if (std::find(pins.begin(), pins.end(), pin) == pins.end()) return ADC_VOLTS / 2;
  ++batteryReads;
  return sketch.batteryVolts;
}
} // namespace uarc
inline int analogRead(uint8_t pin) {
  const int full = 1 << uarc::analogBits;
  return min(int(uarc::analogVolts(pin) / uarc::ADC_VOLTS * full), full - 1);
}
inline uint32_t analogReadMilliVolts(uint8_t pin) {
  return uint32_t(std::lround(uarc::analogVolts(pin) * 1000));
}
#if defined(ARDUINO_ESP32_DEV) || defined(ARDUINO_ESP32S3_DEV)
// The range is always the full 3.3 V, as with the default attenuation.
enum adc_attenuation_t { ADC_0db, ADC_2_5db, ADC_6db, ADC_11db };
inline void analogSetAttenuation(adc_attenuation_t) {}
inline void analogSetPinAttenuation(uint8_t, adc_attenuation_t) {}
#endif
inline void analogReadResolution(int bits) { uarc::analogBits = min(max(bits, 1), 16); }
inline void analogReadAveraging(int) {}
namespace uarc {
struct Pulse {
  double hz = 1000;
  int bits = 8, pin = -1;
  double firstUs = -1;
};
inline int analogWriteBits = 8;
inline std::map<int, Pulse> analogPulses;
// At servo rates only the pulse width counts, as for the Servo library. A faster
// signal is the level that the pin has for at least half of the time.
inline void setPulse(Pulse &p, uint32_t duty) {
  if (p.pin < 0) return;
  const double share = duty / double(1u << p.bits), us = 1e6 / p.hz * share;
  modes[p.pin] = OUTPUT;
  if (p.hz <= 400 && us >= 400 && us <= 2600) {
    if (p.firstUs < 0) p.firstUs = us;
    setOutput(uint8_t(p.pin), std::fabs(us - p.firstUs) >= 100);
  } else {
    digitalWrite(uint8_t(p.pin), share >= 0.49); // 127 of 255 is half.
  }
}
} // namespace uarc
inline void analogWriteResolution(int bits) { uarc::analogWriteBits = min(max(bits, 1), 16); }
inline void analogWriteFrequency(int pin, float hz) {
  if (hz > 0) uarc::analogPulses[pin].hz = hz;
}
inline void analogWrite(uint8_t pin, int duty) {
  uarc::Pulse &p = uarc::analogPulses[pin];
  p.pin = pin;
  p.bits = uarc::analogWriteBits;
  uarc::setPulse(p, uint32_t(max(duty, 0)));
}
inline void digitalWriteFast(uint8_t pin, int level) { digitalWrite(pin, level); }
inline int digitalReadFast(uint8_t pin) { return digitalRead(pin); }
inline void digitalToggle(uint8_t pin) { digitalWrite(pin, !uarc::levels[pin]); }
inline void tone(uint8_t, unsigned, uint32_t = 0) {}
inline void noTone(uint8_t) {}
inline uint32_t pulseIn(uint8_t, int, uint32_t timeout = 1000000) {
  delayMicroseconds(timeout);
  return 0;
}

template <uint32_t (*Clock)()> class ElapsedClock {
  uint32_t start;

 public:
  ElapsedClock(uint32_t v = 0) : start(Clock() - v) {}
  operator uint32_t() const { return Clock() - start; }
  ElapsedClock &operator=(uint32_t v) {
    start = Clock() - v;
    return *this;
  }
  ElapsedClock &operator-=(uint32_t v) {
    start += v;
    return *this;
  }
  ElapsedClock &operator+=(uint32_t v) {
    start -= v;
    return *this;
  }
};
using elapsedMillis = ElapsedClock<millis>;
using elapsedMicros = ElapsedClock<micros>;

class IntervalTimer {
  uarc::Timer timer;

 public:
  ~IntervalTimer() { end(); }
  bool begin(std::function<void()> call, double period) {
    end();
    if (period < 1) return false;
    timer = {call, uint32_t(period), uarc::nowUs + uint32_t(period)};
    uarc::timers.push_back(&timer);
    return true;
  }
  void update(double period) { timer.period = max(uint32_t(period), 1u); }
  void priority(int) {}
  void end() {
    auto &list = uarc::timers;
    list.erase(std::remove(list.begin(), list.end(), &timer), list.end());
  }
};

#ifdef ESP32
#include "EspSystem.h"
#endif
