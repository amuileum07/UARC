#pragma once
#include "Arduino.h"

class Ticker {
  uarc::Alarm alarm;
  void begin(double ms, bool again, std::function<void()> call) {
    alarm.call = std::move(call);
    alarm.start(uint64_t(ms * 1000), again);
  }

 public:
  ~Ticker() { detach(); }
  void attach(float s, std::function<void()> call) { begin(s * 1000.0, true, call); }
  void attach_ms(uint32_t ms, std::function<void()> call) { begin(ms, true, call); }
  void once(float s, std::function<void()> call) { begin(s * 1000.0, false, call); }
  void once_ms(uint32_t ms, std::function<void()> call) { begin(ms, false, call); }
  template <class T> void attach(float s, void (*call)(T), T arg) { begin(s * 1000.0, true, [=] { call(arg); }); }
  template <class T> void attach_ms(uint32_t ms, void (*call)(T), T arg) { begin(ms, true, [=] { call(arg); }); }
  template <class T> void once(float s, void (*call)(T), T arg) { begin(s * 1000.0, false, [=] { call(arg); }); }
  void detach() { alarm.stop(); }
  bool active() const { return alarm.active(); }
};
