#pragma once
// Clock, pins, interrupts and tasks of one complete Arduino sketch. Every task has a
// thread of its own, but only one thread ever runs. All stop at every 5 ms sample.
#include <condition_variable>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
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
  uint32_t period = 0; // Zero stops the timer after one call.
  uint32_t due = 0;
};
struct SketchSetup {
  std::vector<int> deploy;
  size_t mainFrom = 32; // Deploy pins from here on open the second parachute.
  int deployLevel = 1, arm = -1, armLevel = 0, launch = -1, launchLevel = 1;
  std::vector<int> battery;
  double batteryVolts = 0; // At the pin, behind the divider.
};
struct Outputs {
  uint32_t active = 0, fired = 0, activations = 0;
  uint32_t firstUs[2] = {0xffffffff, 0xffffffff};
  uint32_t longestUs[2] = {0, 0}; // The longest signal on one pin of each parachute
  uint32_t sinceUs[32] = {};
  void measure(size_t pin, size_t mainFrom) {
    uint32_t &longest = longestUs[pin >= mainFrom];
    longest = std::max(longest, nowUs - sinceUs[pin]);
  }
};
constexpr uint64_t NEVER = ~uint64_t(0);
struct Task {
  std::string name;
  int priority = 1;
  uint64_t wake = 0, turn = 0;
  const void *object = nullptr; // What the task waits for.
  bool done = false, suspended = false, noticed = false;
  bool hidden = false; // One of the system, which the report leaves out.
  uint32_t notice = 0;
  std::condition_variable ready;
};
struct TaskEnd {};
enum Restart : uint32_t { RUNNING, SOFTWARE, WATCHDOG };

inline SketchSetup sketch;
inline Outputs outputs;
inline bool running = false, armed = false, launched = false, inInterrupt = false;
inline bool busHeld = false; // A chip on the SPI bus is selected.
inline uint32_t tickEnd = 0, busReads = 0, busNacks = 0, nackAddress = 0;
inline std::array<Edge, 256> edges{};
inline std::vector<Timer *> timers;
inline std::vector<std::unique_ptr<Task>> tasks;
inline std::mutex lock;
inline std::condition_variable hostReady;
inline Task *holder = nullptr;  // Who may run now. Null is the simulator.
inline Task *current = nullptr; // The task that runs, or ran last.
inline int critical = 0;
inline uint64_t turns = 0;
inline uint32_t sliceStart = 0, restartReason = RUNNING;
inline std::string failure;
inline bool rebooted = false;
void waitForSample();
void afterSample();
inline void spend(uint32_t us);

// Contents that survive a reboot, such as flash and memory cards.
struct Store {
  std::string name;
  std::function<std::string()> save;
  std::function<void(const std::string &)> load;
};
inline std::vector<Store> &stores() {
  static std::vector<Store> list;
  return list;
}
inline bool keep(const std::string &name, std::function<std::string()> save,
                 std::function<void(const std::string &)> load) {
  stores().push_back({name, save, load});
  return true;
}
inline void packText(std::string &out, const std::string &text) {
  const uint32_t size = uint32_t(text.size());
  out.append(reinterpret_cast<const char *>(&size), 4);
  out += text;
}
inline std::string unpackText(const std::string &in, size_t &at) {
  uint32_t size = 0;
  if (at + 4 > in.size()) return "";
  std::memcpy(&size, in.data() + at, 4);
  const std::string text = in.substr(at + 4, size);
  at += 4 + size_t(size);
  return text;
}

} // namespace uarc
#include "AttitudeModule.h"
#include "RadioModules.h"
namespace uarc {
// Signals from the simulated switches win over whatever the sketch wrote.
inline int inputLevel(uint8_t pin) {
  if (pin == sketch.arm) return armed ? sketch.armLevel : !sketch.armLevel;
  if (pin == sketch.launch) return launched ? sketch.launchLevel : !sketch.launchLevel;
  for (AirModule *radio : radios)
    if (const int level = radio->levelOn(pin); level >= 0) return level;
  if (modes[pin] == OUTPUT || modes[pin] == OUTPUT_OPENDRAIN) return levels[pin];
  return modes[pin] == INPUT_PULLUP;
}
inline void setOutput(uint8_t pin, bool active) {
  for (size_t i = 0; i < sketch.deploy.size() && i < 32; ++i) {
    if (sketch.deploy[i] != pin) continue;
    const uint32_t bit = uint32_t(1) << i;
    if (active && !(outputs.active & bit)) {
      ++outputs.activations;
      outputs.sinceUs[i] = nowUs;
      outputs.fired |= bit;
      uint32_t &first = outputs.firstUs[i >= sketch.mainFrom];
      if (first == 0xffffffff) first = nowUs;
    }
    if (!active && outputs.active & bit) outputs.measure(i, sketch.mainFrom);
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
inline void checkEdge(int pin) {
  if (pin < 0) return;
  Edge &edge = edges[pin];
  const int level = inputLevel(uint8_t(pin));
  if (level == edge.level) return;
  edge.level = level;
  if (edge.mode == CHANGE || edge.mode == (level ? RISING : FALLING)) interrupt(edge.call);
}
inline void checkRadioEdges() {
  if (busHeld) return;
  for (AirModule *radio : radios)
    for (int pin : radio->outputs()) checkEdge(pin);
}
inline void checkEdges() {
  checkEdge(sketch.arm);
  checkEdge(sketch.launch);
  checkRadioEdges();
}

// Hands the only turn to another thread and waits until it comes back.
inline void pass(Task *to) {
  Task *self = current;
  std::unique_lock<std::mutex> guard(lock);
  holder = to;
  if (to)
    to->ready.notify_all();
  else
    hostReady.notify_all();
  if (self->done && to) return; // A finished task never runs again.
  self->ready.wait(guard, [self] { return holder == self; });
  current = self;
}
// Runs whatever is due next until the calling task may go on. Tasks overlap in
// virtual time as if each had a core, so a busy task never starves another one.
inline void schedule() {
  Task *self = current;
  for (;;) {
    Task *next = nullptr;
    for (const auto &item : tasks) {
      Task *t = item.get();
      if (t->done || t->suspended) continue;
      const uint64_t a = max(t->wake, uint64_t(nowUs)),
                     b = next ? max(next->wake, uint64_t(nowUs)) : NEVER;
      if (!next || a < b ||
          (a == b && (t->priority > next->priority ||
                      (t->priority == next->priority && t->turn < next->turn))))
        next = t;
    }
    uint64_t due = next ? next->wake : NEVER;
    for (Timer *t : timers) due = min(due, uint64_t(t->due));
    if (due > nowUs) nowUs = uint32_t(min(due, uint64_t(tickEnd)));
    bool called = false;
    // A callback may stop or start timers.
    const auto pending = timers;
    for (Timer *t : pending)
      if (std::find(timers.begin(), timers.end(), t) != timers.end() && t->due <= nowUs) {
        if (t->period)
          t->due += t->period;
        else
          timers.erase(std::find(timers.begin(), timers.end(), t));
        const auto call = t->call; // The callback may delete its own timer.
        interrupt(call);
        called = true;
      }
    if (called) checkRadioEdges(); // A packet may have left just now.
    if (nowUs >= tickEnd) {
      waitForSample();
      checkEdges();
      afterSample();
    } else if (!called && next && next->wake <= nowUs) {
      next->turn = ++turns;
      sliceStart = nowUs;
      if (next != self) pass(next);
      return;
    }
  }
}
// Virtual time passes only here. The host's own device updates never spend any.
inline void spend(uint32_t us) {
  if (!running || !us) return;
  if (inInterrupt || critical) { // Nothing else can run.
    while (us) {
      const uint32_t step = min(us, tickEnd - nowUs);
      nowUs += step;
      us -= step;
      if (nowUs == tickEnd) waitForSample();
    }
    return;
  }
  const uint32_t end = nowUs + us;
  current->wake = end;
  // Short steps of one task run together, which saves most thread switches.
  if (end < tickEnd && (tasks.size() == 1 || end - sliceStart < 50)) {
    bool quiet = true;
    for (Timer *t : timers) quiet = quiet && t->due > end;
    if (quiet) {
      nowUs = end;
      return;
    }
  }
  schedule();
}
// Blocks the task until the condition holds or the milliseconds are over.
template <class Ready> bool waitFor(const void *object, uint32_t ms, Ready ready) {
  const uint64_t end = ms == 0xffffffff ? NEVER : nowUs + uint64_t(ms) * 1000;
  while (!ready()) {
    if (inInterrupt || nowUs >= end) return false;
    current->object = object;
    current->wake = end;
    schedule();
    current->object = nullptr;
  }
  return true;
}
inline void signal(const void *object) {
  for (const auto &t : tasks)
    if (t->object == object) t->wake = min(t->wake, uint64_t(nowUs));
}
// The simulator starts the board again and keeps what the stores hold.
[[noreturn]] inline void restart(Restart reason) {
  restartReason = reason;
  for (;;) pass(nullptr);
}
inline Task *startTask(const std::string &name, int priority, std::function<void()> body) {
  tasks.push_back(std::make_unique<Task>());
  Task *task = tasks.back().get();
  task->name = name;
  task->priority = priority;
  task->wake = nowUs;
  std::thread([task, body] {
    {
      std::unique_lock<std::mutex> guard(lock);
      task->ready.wait(guard, [task] { return holder == task; });
      current = task;
    }
    try {
      body();
      failure = "The task '" + task->name + "' returned. End a FreeRTOS task with vTaskDelete(NULL).";
    } catch (const TaskEnd &) {
    } catch (const std::exception &error) {
      failure = error.what();
    } catch (...) {
      failure = "Unknown C++ exception";
    }
    inInterrupt = false;
    critical = 0;
    task->done = true;
    if (!failure.empty()) pass(nullptr);
    schedule();
  }).detach();
  return task;
}
inline uint32_t taskCount() {
  return uint32_t(std::count_if(tasks.begin(), tasks.end(), [](const auto &t) { return !t->hidden; }));
}
inline void busTime(int address, size_t bytes, uint32_t hz, bool found, bool sensor) {
  if (found) busReads += sensor;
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
  for (auto *radio : uarc::radios) radio->onPin(pin, level != 0);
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
class __FlashStringHelper;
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
  String(const __FlashStringHelper *text) : String(reinterpret_cast<const char *>(text)) {}
  explicit String(char c) : s(1, c) {}
  template <class T, std::enable_if_t<std::is_integral_v<T>, int> = 0>
  explicit String(T v, int base = 10) : s(integer(v, base)) {}
  explicit String(float v, int digits = 2) : s(number(v, digits)) {}
  explicit String(double v, int digits = 2) : s(number(v, digits)) {}
  const char *c_str() const { return s.c_str(); }
  // Teensy has no iterators for String, so code that needs them fails there too.
#if !defined(ARDUINO_TEENSY41) && !defined(ARDUINO_TEENSY40)
  char *begin() { return s.data(); }
  char *end() { return s.data() + s.size(); }
  const char *begin() const { return s.data(); }
  const char *end() const { return s.data() + s.size(); }
#endif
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
