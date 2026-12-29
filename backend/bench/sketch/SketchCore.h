#pragma once
// Clock, pins and interrupts of one complete Arduino sketch. The sketch runs on
// its own thread, but only one side ever runs: it stops at every 5 ms sample.
#include <functional>
#include <string>
#include <vector>

constexpr int INPUT_PULLDOWN = 4, OUTPUT_OPENDRAIN = 5;
constexpr int RISING = 11, FALLING = 12, CHANGE = 13;

namespace uarc {
struct Edge {
  std::function<void()> call;
  int mode = 0, level = 0;
};
struct Timer {
  std::function<void()> call;
  uint32_t period = 0, due = 0;
};
struct SketchSetup {
  std::vector<int> deploy;
  int deployLevel = 1, arm = -1, armLevel = 0, launch = -1, launchLevel = 1;
};
struct Outputs {
  uint32_t active = 0, fired = 0, activations = 0, firstUs = 0xffffffff;
};
inline SketchSetup sketch;
inline Outputs outputs;
inline bool running = false, armed = false, launched = false, inInterrupt = false;
inline uint32_t tickEnd = 0, busReads = 0, busNacks = 0, nackAddress = 0;
inline std::array<Edge, 256> edges{};
inline std::vector<Timer *> timers;
void waitForSample();
inline void spend(uint32_t us);

} // namespace uarc
#include "SerialModules.h"
namespace uarc {
// Signals from the simulated switches win over whatever the sketch wrote.
inline int inputLevel(uint8_t pin) {
  if (pin == sketch.arm) return armed ? sketch.armLevel : !sketch.armLevel;
  if (pin == sketch.launch) return launched ? sketch.launchLevel : !sketch.launchLevel;
  if (int(pin) == lora.aux) return lora.ready();
  if (modes[pin] == OUTPUT || modes[pin] == OUTPUT_OPENDRAIN) return levels[pin];
  return modes[pin] == INPUT_PULLUP;
}
inline void setOutput(uint8_t pin, bool active) {
  for (size_t i = 0; i < sketch.deploy.size() && i < 32; ++i) {
    if (sketch.deploy[i] != pin) continue;
    const uint32_t bit = uint32_t(1) << i;
    if (active && !(outputs.active & bit)) {
      ++outputs.activations;
      outputs.fired |= bit;
      if (outputs.firstUs == 0xffffffff) outputs.firstUs = nowUs;
    }
    outputs.active = active ? outputs.active | bit : outputs.active & ~bit;
  }
}
inline void checkOutput(uint8_t pin) {
  setOutput(pin, (modes[pin] == OUTPUT || modes[pin] == OUTPUT_OPENDRAIN) &&
                     levels[pin] == sketch.deployLevel);
}
inline void interrupt(const std::function<void()> &call) {
  if (!call || inInterrupt) return;
  inInterrupt = true;
  call();
  inInterrupt = false;
}
inline void checkEdges() {
  for (int pin : {sketch.arm, sketch.launch, lora.aux}) {
    if (pin < 0) continue;
    Edge &edge = edges[pin];
    const int level = inputLevel(pin);
    if (level == edge.level) continue;
    edge.level = level;
    if (edge.mode == CHANGE || edge.mode == (level ? RISING : FALLING)) interrupt(edge.call);
  }
}
// Virtual time passes only here. The host's own device updates never spend any.
inline void spend(uint32_t us) {
  while (running && us) {
    uint32_t step = min(us, tickEnd - nowUs);
    if (!inInterrupt)
      for (Timer *t : timers) step = min(step, t->due > nowUs ? t->due - nowUs : 0);
    nowUs += step;
    us -= step;
    if (!inInterrupt) {
      // A callback may stop or start timers.
      const auto pending = timers;
      for (Timer *t : pending)
        if (std::find(timers.begin(), timers.end(), t) != timers.end() && t->due <= nowUs) {
          t->due += t->period;
          interrupt(t->call);
        }
    }
    if (nowUs == tickEnd) {
      waitForSample();
      checkEdges();
    }
  }
}
inline void busTime(int address, size_t bytes, uint32_t hz, bool found) {
  if (found) ++busReads;
  else {
    ++busNacks;
    nackAddress = uint32_t(address);
  }
  spend(uint32_t(9000000ull * (bytes + 1) / max(hz, uint32_t(10000))));
}
} // namespace uarc

inline uint32_t micros() {
  uarc::spend(1);
  return uarc::nowUs;
}
inline uint32_t millis() { return micros() / 1000; }
inline void delayMicroseconds(uint32_t n) { uarc::spend(n); }
inline void delay(uint32_t n) {
  while (n--) uarc::spend(1000);
}
inline void yield() { uarc::spend(1); }
inline void pinMode(uint8_t pin, int mode) {
  uarc::modes[pin] = mode;
  uarc::checkOutput(pin);
}
inline void digitalWrite(uint8_t pin, int level) {
  uarc::levels[pin] = level != 0;
  if (uarc::onPin) uarc::onPin(pin, level != 0);
  if (pin == uarc::lora.m0 || pin == uarc::lora.m1) uarc::lora.update();
  uarc::checkOutput(pin);
}
inline int digitalRead(uint8_t pin) {
  uarc::spend(1);
  return uarc::inputLevel(pin);
}
inline int digitalPinToInterrupt(int pin) { return pin; }
inline void attachInterrupt(int pin, std::function<void()> call, int mode) {
  if (pin >= 0 && pin < 256) uarc::edges[pin] = {call, mode, uarc::inputLevel(pin)};
}
inline void detachInterrupt(int pin) {
  if (pin >= 0 && pin < 256) uarc::edges[pin].call = nullptr;
}
inline void interrupts() {}
inline void noInterrupts() {}

// The subset of Arduino's String that flight sketches use for logs and commands.
class String {
  std::string s;
  static std::string number(double v, int digits) {
    char buf[64];
    std::snprintf(buf, sizeof(buf), "%.*f", digits, v);
    return buf;
  }
  template <class T> static std::string integer(T v, int base) {
    if (base == 10) return std::to_string(v);
    auto u = static_cast<uint32_t>(v);
    std::string out;
    do {
      out.insert(out.begin(), "0123456789abcdef"[u % base]);
    } while (u /= base);
    return out;
  }

 public:
  String(const char *text = "") : s(text ? text : "") {}
  String(const std::string &text) : s(text) {}
  explicit String(char c) : s(1, c) {}
  template <class T, std::enable_if_t<std::is_integral_v<T>, int> = 0>
  explicit String(T v, int base = 10) : s(integer(v, base)) {}
  explicit String(float v, int digits = 2) : s(number(v, digits)) {}
  explicit String(double v, int digits = 2) : s(number(v, digits)) {}
  const char *c_str() const { return s.c_str(); }
  unsigned length() const { return unsigned(s.size()); }
  bool isEmpty() const { return s.empty(); }
  bool reserve(unsigned) { return true; }
  char charAt(unsigned i) const { return i < s.size() ? s[i] : 0; }
  void setCharAt(unsigned i, char c) {
    if (i < s.size()) s[i] = c;
  }
  char operator[](unsigned i) const { return charAt(i); }
  template <class T> String &operator+=(const T &v) {
    s += String(v).s;
    return *this;
  }
  template <class T> bool concat(const T &v) {
    *this += v;
    return true;
  }
  friend String operator+(String a, const String &b) { return String(a.s + b.s); }
  template <class T> friend String operator+(String a, const T &b) { return a += b; }
  friend String operator+(const char *a, const String &b) { return String(a + b.s); }
  friend bool operator==(const String &a, const String &b) { return a.s == b.s; }
  friend bool operator!=(const String &a, const String &b) { return a.s != b.s; }
  friend bool operator==(const String &a, const char *b) { return a.s == b; }
  friend bool operator!=(const String &a, const char *b) { return a.s != b; }
  friend bool operator<(const String &a, const String &b) { return a.s < b.s; }
  friend std::ostream &operator<<(std::ostream &out, const String &v) { return out << v.s; }
  bool equals(const String &o) const { return s == o.s; }
  bool startsWith(const String &o) const { return s.rfind(o.s, 0) == 0; }
  bool endsWith(const String &o) const {
    return s.size() >= o.s.size() && !s.compare(s.size() - o.s.size(), o.s.size(), o.s);
  }
  int indexOf(char c, unsigned from = 0) const { return int(s.find(c, from)); }
  int indexOf(const String &o, unsigned from = 0) const { return int(s.find(o.s, from)); }
  int lastIndexOf(char c) const { return int(s.rfind(c)); }
  String substring(unsigned from, unsigned to = ~0u) const {
    if (from >= s.size() || to <= from) return "";
    return String(s.substr(from, to - from));
  }
  void remove(unsigned at, unsigned count = ~0u) {
    if (at < s.size()) s.erase(at, count);
  }
  void replace(const String &from, const String &to) {
    if (from.s.empty()) return;
    for (size_t i = 0; (i = s.find(from.s, i)) != std::string::npos; i += to.s.size())
      s.replace(i, from.s.size(), to.s);
  }
  void trim() {
    const char *space = " \t\r\n";
    s.erase(0, min(s.find_first_not_of(space), s.size()));
    s.erase(s.find_last_not_of(space) + 1);
  }
  void toLowerCase() {
    for (char &c : s) c = char(std::tolower(byte(c)));
  }
  void toUpperCase() {
    for (char &c : s) c = char(std::toupper(byte(c)));
  }
  long toInt() const { return std::strtol(s.c_str(), nullptr, 10); }
  float toFloat() const { return std::strtof(s.c_str(), nullptr); }
  double toDouble() const { return std::strtod(s.c_str(), nullptr); }
  void toCharArray(char *out, unsigned size) const {
    if (size) std::snprintf(out, size, "%s", s.c_str());
  }
};
