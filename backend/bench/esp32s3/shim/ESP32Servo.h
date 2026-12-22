#pragma once
struct ESP32PWM {
  static void allocateTimer(int) { output_attempted = true; }
};
struct Servo {
  bool attached() const { return false; }
  void attach(int, int, int) { output_attempted = true; }
  void setPeriodHertz(int) { output_attempted = true; }
  void write(int) { output_attempted = true; }
  void release() { output_attempted = true; }
};
