#pragma once
#include "SPI.h"

namespace uarc {
// Device-local XYZ, in g, degrees/s, microtesla, Pa and degrees Celsius.
// The flight adapter below maps body axes to these sensor axes once.
struct Sample {
  float ax = 0, ay = 0, az = 1, gx = 0, gy = 0, gz = 0;
  float mx = 0, my = 0, mz = 0, pa = 101325, temp = 25;
};

struct Mpu : RegisterBank {
  const bool legacy;
  ConversionClock clock;
  explicit Mpu(bool mpu6050 = false, byte identity = 0x71) : legacy(mpu6050) {
    define(0x75, legacy ? 0x68 : identity);
    define(0x6b, legacy ? 0x40 : 0x01, 0x7f);
    define(0x3a, 0, 0, 0xff);
    readOnly(0x3b, 0x48);
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
  }
  void writeReg(byte a, byte b) override {
    if (a == 0x6b && (b & 0x80)) {
      reset();
      return;
    }
    if (a == 0x6b || a == 0x19 || a == 0x1a) clock.valid = false;
    RegisterBank::writeReg(a, b);
  }
  byte readReg(byte a) override {
    byte b = RegisterBank::readReg(a);
    if (reg[0x37] & 0x10) reg[0x3a] = 0;
    return b;
  }
  void update(const Sample &s) {
    const byte filter = reg[0x1a] & 7;
    const uint32_t tick = (filter == 0 || filter == 7) ? 125 : 1000;
    if (!online || (reg[0x6b] & 0x40) || !clock.due(tick * (1 + reg[0x19]))) return;
    const float accel = 16384.f / (1 << ((reg[0x1c] >> 3) & 3));
    const float gyro = 32768.f / (250 << ((reg[0x1b] >> 3) & 3));
    set16be(0x3b, counts(s.ax, accel));
    set16be(0x3d, counts(s.ay, accel));
    set16be(0x3f, counts(s.az, accel));
    set16be(0x41, legacy ? counts(s.temp - 36.53f, 340.f) : counts(s.temp - 21, 333.87f));
    set16be(0x43, counts(s.gx, gyro));
    set16be(0x45, counts(s.gy, gyro));
    set16be(0x47, counts(s.gz, gyro));
    reg[0x3a] |= 1;
  }
};

struct Ak8963 : RegisterBank {
  ConversionClock clock;
  Ak8963() {
    define(0x00, 0x48);
    readOnly(2, 9);
    for (byte a : {0x10, 0x11, 0x12}) define(a, 128);
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
  }
  void writeReg(byte a, byte b) override {
    if (a == 0x0b && (b & 1)) {
      reset();
      return;
    }
    if (a == 0x0a) {
      reg[2] = 0;
      clock.valid = false;
    }
    RegisterBank::writeReg(a, b);
  }
  byte readReg(byte a) override {
    if (a == 9) reg[2] = 0; // ST2 terminates the block read
    return reg[a];
  }
  void update(const Sample &s) {
    const byte mode = reg[10] & 15;
    if (!online || (mode != 1 && mode != 2 && mode != 6) || !clock.due(mode == 2 ? 125000 : 10000))
      return;
    const bool wide = reg[10] & 16;
    const float scale = wide ? 1.f / 0.15f : 1.f / 0.6f;
    reg[2] = (reg[2] & 1) ? 3 : 1;
    reg[9] = wide ? 0x10 : 0;
    for (float v : {s.mx, s.my, s.mz})
      if (std::abs(v) > 4912) reg[9] |= 8;
    set16le(3, counts(s.mx, scale));
    set16le(5, counts(s.my, scale));
    set16le(7, counts(s.mz, scale));
    if (mode == 1) reg[10] &= 0xf0;
  }
};

struct Bmp581 : RegisterBank {
  ConversionClock clock;
  Bmp581() {
    define(1, 0x50);
    define(0x27, 0x10, 0, 0xff);
    define(0x28, 0x02);
    define(0x37, 0x80, 0xff);
    readOnly(0x1d, 0x22);
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
  }
  void writeReg(byte a, byte b) override {
    if (a == 0x7e) {
      if (b == 0xb6) reset();
      return;
    }
    if (a == 0x37 || a == 0x36) clock.valid = false;
    RegisterBank::writeReg(a, b);
  }
  void update(const Sample &s) {
    // ODR_CONFIG[6:2], frequencies in millihertz (including sub-Hz modes).
    static constexpr uint32_t rates[] = {
        240000, 218500, 199100, 179200, 160000, 149300, 140000, 129800, 120000, 110100, 100200,
        89600,  80000,  70000,  60000,  50000,  45000,  40000,  35000,  30000,  25000,  20000,
        15000,  10000,  5000,   4000,   3000,   2000,   1000,   500,    250,    125};
    const byte mode = reg[0x37] & 3;
    if (!online || !mode || !clock.due(1000000000u / rates[(reg[0x37] >> 2) & 31])) return;
    const auto t = std::lround(std::clamp(s.temp * 65536.f, -8388608.f, 8388607.f));
    set24le(0x1d, static_cast<uint32_t>(t));
    if (reg[0x36] & 0x40)
      set24le(0x20, static_cast<uint32_t>(std::lround(std::clamp(s.pa * 64.f, 0.f, 16777215.f))));
    reg[0x27] |= 1;
    if (mode == 2) reg[0x37] &= 0xfc; // forced conversion returns to standby
  }
};

struct Sensors {
  Mpu imu;
  Ak8963 mag;
  Bmp581 baro;
  void attach(TwoWire &wire, byte mpuAddress = 0x68, byte bmpAddress = 0x47) {
    wire.attach(mpuAddress, imu);
    wire.attach(0x0c, mag);
    wire.attach(bmpAddress, baro);
  }
  void setOnline(bool imuOk, bool baroOk) {
    if (!imuOk) imu.clock.valid = mag.clock.valid = false;
    if (!baroOk) baro.clock.valid = false;
    imu.online = mag.online = imuOk;
    baro.online = baroOk;
  }
  void sample(float pa, float ax, float ay, float az, float gx, float gy, float gz,
              bool imuOk = true, bool baroOk = true) {
    setOnline(imuOk, baroOk);
    Sample s{ax, az, -ay, gx, gz, -gy};
    s.pa = pa;
    imu.update(s);
    mag.update(s);
    baro.update(s);
  }
};
} // namespace uarc
