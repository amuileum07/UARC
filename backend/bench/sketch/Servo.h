#pragma once
// A servo on a deploy pin counts as a release once it leaves its first position.
#include "Arduino.h"

class Servo {
  int pin = -1, first = -1, now = 90, low = 544, high = 2400;

 public:
  int attach(int p, int lowUs = 544, int highUs = 2400) {
    pin = p;
    low = lowUs;
    high = highUs;
    return p;
  }
  void detach() { pin = -1; }
  void release() { pin = -1; }
  bool attached() const { return pin >= 0; }
  void write(int angle) {
    if (angle >= low) return writeMicroseconds(angle);
    now = min(max(angle, 0), 180);
    if (pin < 0) return;
    if (first < 0) first = now;
    uarc::setOutput(uint8_t(pin), abs(now - first) >= 10);
  }
  void writeMicroseconds(int us) { write(int(map(min(max(us, low), high), low, high, 0, 180))); }
  int read() const { return now; }
  void setPeriodHertz(int) {}
};
using PWMServo = Servo;
struct ESP32PWM {
  static void allocateTimer(int) {}
};
