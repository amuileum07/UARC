#pragma once
struct SimulatedWire {
  void begin(int = 0, int = 0) {}
  void setClock(int) {}
  void beginTransmission(int) {}
  void write(uint8_t) {}
  int endTransmission(bool = true) {
#ifdef UARC_OFFLINE
    if (frame.flags & NO_IMU) return 2;
#endif
    return 0;
  }
  size_t requestFrom(int, int n) { return n == 1 ? 1 : 0; }
  int read() { return MPU9250_WHOAMI_DEFAULT_VALUE; }
} Wire;
