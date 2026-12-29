#pragma once
#include "Arduino.h"
// Compiles, but nothing is ever wired to a software port.
class SoftwareSerial : public HardwareSerial {
 public:
  SoftwareSerial(int, int, bool = false) : HardwareSerial(-1) {}
  bool listen() { return true; }
  bool isListening() { return true; }
  bool overflow() { return false; }
};
