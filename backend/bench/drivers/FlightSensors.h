#pragma once
// I2C front-end shared by the staged flight source and the native register bench.
// No simulation truth, controller state, output pins or storage dependencies.
#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <stdint.h>

namespace uarc {
enum class Motion { Mpu9250, Mpu6050, Mpu6500, Icm42688, Lsm6dsox, Lsm6dso32, Bmi088 };
enum class Pressure { Bmp581, Bmp280, Bme280, Bmp388, Bmp390, Lps22hh, Ms5611 };

class FlightSensors {
  TwoWire &bus;
  uint8_t coefficients[24]{};
  uint16_t prom[8]{};
  uint32_t started = 0, d2 = 0;
  uint8_t converting = 0;
  bool fresh = false;
  float lastPa = 0, lastTemp = 0;
  static constexpr uint8_t window = 8;
  float bmpWindow[window]{};
  uint8_t bmpIndex = 0, bmpUsed = 0;

  bool write(uint8_t addr, uint8_t cmd, int value = -1) {
    bus.beginTransmission(addr);
    bool ok = bus.write(cmd) == 1;
    if (value >= 0) ok = bus.write(uint8_t(value)) == 1 && ok;
    return bus.endTransmission() == 0 && ok;
  }
  bool read(uint8_t addr, uint8_t reg, uint8_t *out, uint8_t count) {
    bus.beginTransmission(addr);
    const bool sent = bus.write(reg) == 1;
    if (bus.endTransmission(false) != 0 || !sent || bus.requestFrom(addr, count) != count)
      return false;
    for (uint8_t i = 0; i < count; ++i) {
      int value = bus.read();
      if (value < 0) return false;
      out[i] = uint8_t(value);
    }
    return true;
  }
  bool id(uint8_t addr, uint8_t reg, uint8_t expected) {
    uint8_t value;
    return read(addr, reg, &value, 1) && value == expected;
  }
  static uint16_t le(const uint8_t *p) { return uint16_t(p[1]) << 8 | p[0]; }
  static int16_t be(const uint8_t *p) { return int16_t(uint16_t(p[0]) << 8 | p[1]); }
  static int16_t s16(const uint8_t *p) { return int16_t(le(p)); }
  static uint32_t le24(const uint8_t *p) { return uint32_t(p[2]) << 16 | le(p); }

  // Bosch BMP3 factory coefficients and floating-point compensation.
  void compensateBmp3(const uint8_t *raw) {
    auto *c = coefficients;
    const double x = le24(raw + 3) - 256. * le(c);
    const double t = x * (ldexp(le(c + 2), -30) + x * ldexp(int8_t(c[4]), -48));
    const double p = le24(raw);
    const double off =
        8. * le(c + 11) + t * (ldexp(le(c + 13), -6) +
                               t * (ldexp(int8_t(c[15]), -8) + t * ldexp(int8_t(c[16]), -15)));
    const double gain = ldexp(s16(c + 5) - 16384, -20) +
                        t * (ldexp(s16(c + 7) - 16384, -29) +
                             t * (ldexp(int8_t(c[9]), -32) + t * ldexp(int8_t(c[10]), -37)));
    const double quadratic = ldexp(s16(c + 17) + t * int8_t(c[19]), -48);
    lastPa = float(off + p * (gain + p * (quadratic + p * ldexp(int8_t(c[20]), -65))));
    lastTemp = float(t);
  }

  // Bosch BMP280 and BME280 factory coefficients and floating-point compensation.
  bool bmp2() const { return barometer == Pressure::Bmp280 || barometer == Pressure::Bme280; }
  void compensateBmp2(const uint8_t *raw) {
    const auto *c = coefficients;
    auto adc = [](const uint8_t *p) {
      return double(uint32_t(p[0]) << 12 | uint32_t(p[1]) << 4 | p[2] >> 4);
    };
    const double x = adc(raw + 3) / 16384. - le(c) / 1024.;
    const double fine = x * s16(c + 2) + x * x / 64. * s16(c + 4);
    lastTemp = float(fine / 5120.);
    const double a = fine / 2. - 64000.;
    const double off = (a * a * s16(c + 16) / 32768. + a * s16(c + 14) * 2.) / 4. +
                       s16(c + 12) * 65536.;
    const double gain =
        (1. + (s16(c + 10) * a * a / 524288. + s16(c + 8) * a) / 524288. / 32768.) * le(c + 6);
    if (gain <= 0) {
      lastPa = 0;
      return;
    }
    const double p = (1048576. - adc(raw) - off / 4096.) * 6250. / gain;
    lastPa = float(p + (s16(c + 22) * p * p / 2147483648. + p * s16(c + 20) / 32768. +
                        s16(c + 18)) / 16.);
  }

  bool readProm() {
    uint16_t remainder = 0;
    for (unsigned i = 0; i < 8; ++i) {
      uint8_t p[2];
      if (!read(baroAddress, 0xa0 + 2 * i, p, 2)) return false;
      prom[i] = uint16_t(be(p));
      if (i > 0 && i < 7 && (prom[i] == 0 || prom[i] == 0xffff)) return false;
      if (i == 7) p[1] = 0;
      for (auto b : p) {
        remainder ^= b;
        for (int j = 0; j < 8; ++j)
          remainder = (remainder << 1) ^ ((remainder & 0x8000) ? 0x3000 : 0);
      }
    }
    return (remainder >> 12) == (prom[7] & 15);
  }

  void compensateMs5611(uint32_t d1) {
    const double dt = d2 - 256. * prom[5];
    double t = 2000. + dt * prom[6] / 8388608.;
    double off = 65536. * prom[2] + prom[4] * dt / 128.;
    double sens = 32768. * prom[1] + prom[3] * dt / 256.;
    if (t < 2000.) {
      double q = (t - 2000.) * (t - 2000.);
      off -= 2.5 * q;
      sens -= 1.25 * q;
      if (t < -1500.) {
        q = (t + 1500.) * (t + 1500.);
        off -= 7. * q;
        sens -= 5.5 * q;
      }
      t -= dt * dt / 2147483648.;
    }
    lastTemp = float(t / 100.);
    lastPa = float((d1 * sens / 2097152. - off) / 32768.);
  }

 public:
  Motion motion = Motion::Mpu9250;
  Pressure barometer = Pressure::Bmp581;
  uint8_t imuAddress = 0x68, baroAddress = 0x47, gyroAddress = 0x68;
  explicit FlightSensors(TwoWire &wire) : bus(wire) {}
  bool customMotion() const { return motion != Motion::Mpu9250 && motion != Motion::Mpu6050; }
  bool lsm() const { return motion == Motion::Lsm6dsox || motion == Motion::Lsm6dso32; }
  bool customPressure() const { return barometer != Pressure::Bmp581; }
  uint8_t identity() const {
    return motion == Motion::Mpu6500    ? 0x70
           : motion == Motion::Icm42688 ? 0x47
           : lsm()                      ? 0x6c
                                        : 0x1e;
  }
  bool beginMotion() {
    const auto a = imuAddress;
    if (motion == Motion::Icm42688) {
      if (!write(a, 0x76, 0) || !id(a, 0x75, identity()) || !write(a, 0x4f, 7) ||
          !write(a, 0x50, 7) || !write(a, 0x4e, 0x0f))
        return false;
      delay(50);
      return true;
    }
    if (motion == Motion::Mpu6500) {
      if (!id(a, 0x75, identity()) || !write(a, 0x6b, 1)) return false;
      delay(10);
      // 92 Hz filters, 200 Hz output, 2000 deg/s and 16 g.
      return write(a, 0x1a, 2) && write(a, 0x1d, 2) && write(a, 0x19, 4) && write(a, 0x1b, 0x18) &&
             write(a, 0x1c, 0x18);
    }
    if (lsm()) {
      // The same range bits select 16 g on the DSOX and 32 g on the DSO32.
      return id(a, 0x0f, identity()) && write(a, 0x12, 0x44) && write(a, 0x10, 0x54) &&
             write(a, 0x11, 0x5c);
    }
    if (motion != Motion::Bmi088 || !id(a, 0, identity()) || !id(gyroAddress, 0, 0x0f) ||
        !write(a, 0x7c, 0))
      return false;
    delay(5);
    if (!write(a, 0x7d, 4)) return false;
    delay(5);
    return write(a, 0x40, 0xa9) && write(a, 0x41, 3) && write(gyroAddress, 0x0f, 0) &&
           write(gyroAddress, 0x10, 0x02);
  }
  template <class Sample> bool readMotion(Sample &s) {
    const auto a = imuAddress;
    uint8_t data[14]{};
    float acc[3], gyr[3], temp;
    if (motion == Motion::Icm42688) {
      if (!read(a, 0x1d, data, 14)) return false;
      temp = 25 + be(data) / 132.48f;
      for (int i = 0; i < 3; ++i) {
        acc[i] = be(data + 2 + 2 * i) / 2048.f;
        gyr[i] = be(data + 8 + 2 * i) / 16.384f;
      }
    } else if (motion == Motion::Mpu6500) {
      if (!read(a, 0x3b, data, 14)) return false;
      temp = 21 + be(data + 6) / 333.87f;
      for (int i = 0; i < 3; ++i) {
        acc[i] = be(data + 2 * i) / 2048.f;
        gyr[i] = be(data + 8 + 2 * i) / 16.384f;
      }
    } else if (lsm()) {
      const float scale = motion == Motion::Lsm6dso32 ? 0.000976f : 0.000488f;
      if (!read(a, 0x20, data, 14)) return false;
      temp = 25 + s16(data) / 256.f;
      for (int i = 0; i < 3; ++i) {
        acc[i] = s16(data + 8 + 2 * i) * scale;
        gyr[i] = s16(data + 2 + 2 * i) * 0.07f;
      }
    } else if (motion == Motion::Bmi088) {
      if (!read(a, 0x12, data, 6) || !read(gyroAddress, 2, data + 6, 6) ||
          !read(a, 0x22, data + 12, 2))
        return false;
      int code = int(data[12]) << 3 | data[13] >> 5;
      temp = 23 + (code > 1023 ? code - 2048 : code) / 8.f;
      for (int i = 0; i < 3; ++i) {
        acc[i] = s16(data + 2 * i) * (24.f / 32768);
        gyr[i] = s16(data + 6 + 2 * i) / 16.384f;
      }
    } else
      return false;
    s.axG = acc[0];
    s.ayG = acc[1];
    s.azG = acc[2];
    s.gxDps = gyr[0];
    s.gyDps = gyr[1];
    s.gzDps = gyr[2];
    s.temperatureC = temp;
    s.mxUt = s.myUt = s.mzUt = 0;
    return true;
  }

  bool beginPressure() {
    bmpIndex = bmpUsed = 0;
    const auto a = baroAddress;
    if (barometer == Pressure::Ms5611) {
      converting = 0;
      fresh = false;
      if (!write(a, 0x1e)) return false;
      delay(4);
      return readProm();
    }
    if (barometer == Pressure::Lps22hh)
      return id(a, 15, 0xb3) && write(a, 0x11, 0x10) && write(a, 0x10, 0x42);
    if (bmp2())
      return id(a, 0xd0, barometer == Pressure::Bme280 ? 0x60 : 0x58) &&
             read(a, 0x88, coefficients, 24) && le(coefficients) != 0 && le(coefficients + 6) != 0 &&
             write(a, 0xf4, 0) && write(a, 0xf5, 0) && write(a, 0xf4, 0x2f);
    if (barometer == Pressure::Bmp388 || barometer == Pressure::Bmp390)
      return id(a, 0, barometer == Pressure::Bmp390 ? 0x60 : 0x50) &&
             read(a, 0x31, coefficients, 21) && le(coefficients + 2) != 0 && write(a, 0x1b, 0) &&
             write(a, 0x1c, 2) && write(a, 0x1d, 2) && write(a, 0x1b, 0x33);
    return false;
  }

  // Called every control tick. Never wait for an ADC conversion in the loop.
  void servicePressure(uint32_t nowUs) {
    if (barometer != Pressure::Ms5611) return;
    uint8_t next = 0x54; // D2, OSR 1024
    if (converting) {
      if (nowUs - started < 2280) return;
      uint8_t data[3];
      if (!read(baroAddress, 0, data, 3)) {
        fresh = false;
        converting = 0;
        return;
      }
      const uint32_t adc = uint32_t(data[0]) << 16 | uint32_t(data[1]) << 8 | data[2];
      if (!adc || adc == 0xffffff) {
        fresh = false;
        converting = 0;
        return;
      }
      if (converting == 0x54) {
        d2 = adc;
        next = 0x44;
      } else {
        compensateMs5611(adc);
        fresh = true;
      }
    }
    converting = write(baroAddress, next) ? next : 0;
    if (!converting) fresh = false;
    started = nowUs;
  }

  bool readPressure(float &hpa, float &temp) {
    uint8_t data[6];
    if (barometer == Pressure::Ms5611) {
      if (!fresh) return false;
      fresh = false;
    } else if (barometer == Pressure::Lps22hh) {
      if (!read(baroAddress, 0x28, data, 5)) return false;
      lastPa = le24(data) / 40.96f;
      lastTemp = s16(data + 3) / 100.f;
    } else {
      if (!read(baroAddress, bmp2() ? 0xf7 : 4, data, 6)) {
        bmpIndex = bmpUsed = 0;
        return false;
      }
      if (bmp2()) compensateBmp2(data);
      else compensateBmp3(data);
      // Average eight consecutive Bosch samples at 50 Hz. Keep the 70 ms
      // group delay in the closed loop. Discard history on bus loss.
      bmpWindow[bmpIndex++] = lastPa;
      bmpIndex %= window;
      if (bmpUsed < window) ++bmpUsed;
      double sum = 0;
      for (uint8_t i = 0; i < bmpUsed; ++i) sum += bmpWindow[i];
      lastPa = float(sum / bmpUsed);
    }
    hpa = lastPa / 100.f;
    temp = lastTemp;
    return isfinite(hpa) && isfinite(temp) && hpa > 0;
  }
};
} // namespace uarc
