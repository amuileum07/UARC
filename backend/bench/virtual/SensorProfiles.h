#pragma once
#include "Devices.h"

namespace uarc {
// Additional PC devices are opt-in. Several real parts share addresses, so
// attach the part used by the driver to the chosen bus, never all at once.
inline void vectorLE(Registers &d, byte addr, float x, float y, float z, float scale) {
  d.set16le(addr, counts(x, scale));
  d.set16le(addr + 2, counts(y, scale));
  d.set16le(addr + 4, counts(z, scale));
}
inline uint32_t adc24(double v) {
  return static_cast<uint32_t>(std::lround(std::clamp(v, 0., 16777215.)));
}

struct Bmp3 : RegisterBank {
  ConversionClock clock;
  explicit Bmp3(bool bmp390 = true) {
    define(0, bmp390 ? 0x60 : 0x50);
    define(3, 0x10);
    readOnly(4, 9);
    define(0x11, 0x01, 0, 0xff);
    define(0x1b, 0, 0x33);
    define(0x1d, 0, 0x1f);
    // Synthetic calibration PROM. Bosch's compensation polynomial reduces
    // to T=(rawT-6400000)/32768 C and P=rawP/128 Pa for this fixture.
    readOnly(0x31, 0x45);
    set16le(0x31, 25000);
    set16le(0x33, -32768); // unsigned par_t2 = 32768
    set16le(0x36, 24576);
    set16le(0x38, 16384);
    initial = reg;
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
  }
  void writeReg(byte a, byte v) override {
    if (a == 0x7e) {
      if (v == 0xb6) reset();
      return;
    }
    if (a == 0x1b || a == 0x1d) clock.valid = false;
    RegisterBank::writeReg(a, v);
  }
  byte readReg(byte a) override {
    if (a >= 4 && a <= 6) reg[3] &= ~0x20;
    if (a >= 7 && a <= 9) reg[3] &= ~0x40;
    return RegisterBank::readReg(a);
  }
  void update(const Sample &s) {
    byte mode = reg[0x1b] >> 4;
    if (!online || !mode || !clock.due(5000u << min(17, int(reg[0x1d])))) return;
    if (reg[0x1b] & 1) {
      set24le(4, adc24(s.pa * 128.));
      reg[3] |= 0x20;
    }
    if (reg[0x1b] & 2) {
      set24le(7, adc24(6400000. + s.temp * 32768.));
      reg[3] |= 0x40;
    }
    if (mode != 3) reg[0x1b] &= 3;
  }
};

// BMP280 and BME280. The calibration words are those of the BMP280 data sheet's
// worked example, so a driver has to apply the whole compensation polynomial.
struct Bmp2 : RegisterBank {
  static constexpr uint16_t T1 = 27504, P1 = 36477;
  static constexpr int16_t T[] = {26435, -1000};
  static constexpr int16_t P[] = {-10685, 3024, 2855, 140, -7, 15500, -14600, 6000};
  const bool humid;
  ConversionClock clock;
  double filteredP = 0, filteredT = 0;
  bool primed = false;

  explicit Bmp2(bool bme280 = false) : humid(bme280) {
    define(0xd0, humid ? 0x60 : 0x58);
    readOnly(0x88, 0xa1);
    set16le(0x88, T1);
    for (int i = 0; i < 2; ++i) set16le(byte(0x8a + 2 * i), T[i]);
    set16le(0x8e, P1);
    for (int i = 0; i < 8; ++i) set16le(byte(0x90 + 2 * i), P[i]);
    define(0xf3, 0);
    define(0xf4, 0, 0xff);
    define(0xf5, 0, 0xfd);
    readOnly(0xf7, 0xfe);
    reg[0xf7] = reg[0xfa] = 0x80; // Values before the first measurement.
    if (humid) {
      // Assumed humidity words. A constant count decodes to about 41 %RH.
      readOnly(0xe1, 0xe7);
      reg[0xa1] = 75;
      set16le(0xe1, 370);
      reg[0xe4] = 313 >> 4;
      reg[0xe5] = (313 & 15) | (50 & 15) << 4;
      reg[0xe6] = 50 >> 4;
      reg[0xe7] = 30;
      define(0xf2, 0, 7);
      reg[0xfd] = 0x80;
    }
    initial = reg;
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
    primed = false;
  }
  void writeReg(byte a, byte v) override {
    if (a == 0xe0) {
      if (v == 0xb6) reset();
      return;
    }
    if (a == 0xf4 || a == 0xf5) clock.valid = false;
    RegisterBank::writeReg(a, v);
  }
  static double fine(double adc) {
    const double x = adc / 16384. - T1 / 1024.;
    return x * T[0] + x * x / 64. * T[1];
  }
  static double pressure(double adc, double fine) {
    double a = fine / 2. - 64000.;
    double b = a * a * P[4] / 32768. + a * P[3] * 2.;
    b = b / 4. + P[2] * 65536.;
    a = (P[1] * a * a / 524288. + P[0] * a) / 524288.;
    a = (1. + a / 32768.) * P1;
    const double p = (1048576. - adc - b / 4096.) * 6250. / a;
    return p + (P[7] * p * p / 2147483648. + p * P[6] / 32768. + P[5]) / 16.;
  }
  // Smallest 20-bit count whose value passes the target.
  template <class Rises> static uint32_t solve(Rises passed) {
    uint32_t low = 0, high = 0xfffff;
    while (low < high) {
      const uint32_t middle = (low + high) / 2;
      if (passed(middle)) high = middle;
      else low = middle + 1;
    }
    return low;
  }
  static int samples(int code) { return code ? 1 << (min(code, 5) - 1) : 0; }
  uint32_t period() const {
    const int t = samples(reg[0xf4] >> 5), p = samples((reg[0xf4] >> 2) & 7);
    const int h = humid ? samples(reg[0xf2] & 7) : 0;
    const uint32_t busy = 1000 + 2000 * t + (p ? 2000 * p + 500 : 0) + (h ? 2000 * h + 500 : 0);
    const uint32_t idle[] = {500,    62500,   125000,  250000,
                             500000, 1000000, 2000000, 4000000};
    const byte code = reg[0xf5] >> 5;
    return busy + (humid && code > 5 ? (code == 6 ? 10000 : 20000) : idle[code]);
  }
  void store(byte at, double count) {
    const uint32_t raw = uint32_t(std::lround(count)) << 4;
    reg[at] = byte(raw >> 16);
    reg[at + 1] = byte(raw >> 8);
    reg[at + 2] = byte(raw);
  }
  void update(const Sample &s) {
    const byte mode = reg[0xf4] & 3;
    if (!online || !mode || !clock.due(period())) return;
    if (mode != 3) reg[0xf4] &= 0xfc; // A forced measurement returns to sleep.
    if (!(reg[0xf4] >> 5)) return;    // Pressure needs the temperature.
    const uint32_t t = solve([&](uint32_t adc) { return fine(adc) >= s.temp * 5120.; });
    const double heat = fine(t);
    const uint32_t p = solve([&](uint32_t adc) { return pressure(adc, heat) <= s.pa; });
    const int code = (reg[0xf5] >> 2) & 7;
    const double weight = code ? 1 << min(code, 4) : 1;
    filteredT = primed ? (filteredT * (weight - 1) + t) / weight : t;
    filteredP = primed ? (filteredP * (weight - 1) + p) / weight : p;
    primed = true;
    store(0xfa, filteredT);
    if ((reg[0xf4] >> 2) & 7) store(0xf7, filteredP);
    if (humid && (reg[0xf2] & 7)) reg[0xfd] = 0x6b;
  }
};

struct Lps22hh : RegisterBank {
  ConversionClock clock;
  Lps22hh() {
    define(0x0f, 0xb3);
    define(0x11, 0x10, 0xfb);
    readOnly(0x27, 0x2c);
  }
  void reset() override {
    RegisterBank::reset();
    clock = {};
  }
  void writeReg(byte a, byte v) override {
    if (a == 0x11 && (v & 4)) {
      reset();
      return;
    }
    if (a == 0x10 || (a == 0x11 && (v & 1))) clock.valid = false;
    RegisterBank::writeReg(a, v);
  }
  byte readReg(byte a) override {
    if (a == 0x2a) reg[0x27] &= ~0x11;
    if (a == 0x2c) reg[0x27] &= ~0x22;
    return reg[a];
  }
  void update(const Sample &s) {
    static constexpr unsigned hz[] = {0, 1, 10, 25, 50, 75, 100, 200};
    const unsigned rate = hz[(reg[0x10] >> 4) & 7];
    if (!online || (!rate && !(reg[0x11] & 1)) || !clock.due(rate ? 1000000 / rate : 0)) return;
    set24le(0x28, adc24(s.pa * 40.96));
    set16le(0x2b, counts(s.temp, 100));
    reg[0x27] |= 3 | ((reg[0x27] & 3) << 4);
    reg[0x11] &= ~1;
  }
};

struct Lsm6dsox : RegisterBank {
  const bool wide; // The LSM6DSO32 has the same registers and twice the range.
  ConversionClock acc, gyro;
  explicit Lsm6dsox(bool dso32 = false) : wide(dso32) {
    define(0x0f, 0x6c);
    define(0x12, 0x04, 0xfe);
    define(0x1e, 0);
    readOnly(0x20, 0x2d);
  }
  void reset() override {
    RegisterBank::reset();
    acc = gyro = {};
  }
  void writeReg(byte a, byte v) override {
    if (a == 0x12 && (v & 1)) {
      reset();
      return;
    }
    if (a == 0x10) acc.valid = false;
    if (a == 0x11) gyro.valid = false;
    RegisterBank::writeReg(a, v);
  }
  byte readReg(byte a) override {
    if (a == 0x2d) reg[0x1e] &= ~1;
    if (a == 0x27) reg[0x1e] &= ~2;
    if (a == 0x21) reg[0x1e] &= ~4;
    return reg[a];
  }
  void update(const Sample &s) {
    static constexpr uint32_t period[] = {0,    80000, 38462, 19231, 9615, 4808,
                                          2404, 1200,  600,   300,   150};
    static constexpr float accel[] = {0.061f, 0.488f, 0.122f, 0.244f};
    const byte a = reg[0x10] >> 4, g = reg[0x11] >> 4;
    if (!online) return;
    if (a && a <= 10 && acc.due(period[a])) {
      vectorLE(*this, 0x28, s.ax, s.ay, s.az, 1000 / (accel[(reg[0x10] >> 2) & 3] * (wide ? 2 : 1)));
      reg[0x1e] |= 5;
    }
    if (g && g <= 10 && gyro.due(period[g])) {
      const float gain = reg[0x11] & 2 ? 4.375f : 8.75f * (1 << ((reg[0x11] >> 2) & 3));
      vectorLE(*this, 0x22, s.gx, s.gy, s.gz, 1000 / gain);
      reg[0x1e] |= 6;
    }
    if (reg[0x1e] & 4) set16le(0x20, counts(s.temp - 25, 256));
  }
};

struct Icm42688 : RegisterBank {
  std::array<std::array<byte, 128>, 4> banks{};
  ConversionClock acc, gyro;
  Icm42688() {
    define(0x75, 0x47);
    define(0x2d, 0x10, 0, 0xff);
    define(0x4e, 0, 0x3f);
    define(0x4f, 0x06, 0xef);
    define(0x50, 0x06, 0x6f);
    define(0x76, 0, 7);
    readOnly(0x1d, 0x2c);
  }
  void reset() override {
    RegisterBank::reset();
    banks = {};
    acc = gyro = {};
  }
  void writeReg(byte a, byte v) override {
    if (a == 0x76) {
      if ((v & 7) <= 4) reg[a] = v & 7;
      return;
    }
    if (reg[0x76]) {
      banks[reg[0x76] - 1][a & 127] = v;
      return;
    }
    if (a == 0x11 && (v & 1)) {
      reset();
      return;
    }
    if (a >= 0x4e && a <= 0x50) acc.valid = gyro.valid = false;
    RegisterBank::writeReg(a, v);
  }
  byte readReg(byte a) override {
    if (a != 0x76 && reg[0x76]) return banks[reg[0x76] - 1][a & 127];
    return RegisterBank::readReg(a);
  }
  void update(const Sample &s) {
    static constexpr uint32_t period[] = {0,     31,    63,    125,   250,    500,    1000,   5000,
                                          10000, 20000, 40000, 80000, 160000, 320000, 640000, 2000};
    if (!online) return;
    const byte a = reg[0x50], g = reg[0x4f];
    bool fresh = false;
    if ((reg[0x4e] & 2) && acc.due(period[a & 15])) {
      const float k = 2048.f * (1 << ((a >> 5) & 3));
      set16be(0x1f, counts(s.ax, k));
      set16be(0x21, counts(s.ay, k));
      set16be(0x23, counts(s.az, k));
      fresh = true;
    }
    if ((reg[0x4e] & 0x0c) == 0x0c && gyro.due(period[g & 15])) {
      const float k = 16.384f * (1 << (g >> 5));
      set16be(0x25, counts(s.gx, k));
      set16be(0x27, counts(s.gy, k));
      set16be(0x29, counts(s.gz, k));
      fresh = true;
    }
    if (fresh) {
      reg[0x2d] |= 8;
      set16be(0x1d, counts(s.temp - 25, 132.48f));
    }
  }
};

struct Bmi088 {
  struct Accel : RegisterBank {
    ConversionClock clock;
    Accel() {
      define(0, 0x1e);
      define(3, 0, 0, 0x80);
      define(0x40, 0xa8, 0xff);
      define(0x41, 1, 3);
      define(0x7c, 3, 3);
      define(0x7d, 0, 4);
      readOnly(0x12, 0x1a);
      readOnly(0x22, 0x23);
    }
    void reset() override {
      RegisterBank::reset();
      clock = {};
    }
    void writeReg(byte a, byte v) override {
      if (a == 0x7e && v == 0xb6) {
        reset();
        return;
      }
      if (a >= 0x40) clock.valid = false;
      RegisterBank::writeReg(a, v);
    }
    void update(const Sample &s) {
      const byte odr = reg[0x40] & 15;
      if (!online || !(reg[0x7d] & 4) || reg[0x7c] || odr < 5 || odr > 12 ||
          !clock.due(80000u >> (odr - 5)))
        return;
      vectorLE(*this, 0x12, s.ax, s.ay, s.az, 32768.f / (3 << reg[0x41]));
      const int t = std::clamp(int(std::lround((s.temp - 23) * 8)), -1024, 1023);
      reg[0x22] = (t & 2047) >> 3;
      reg[0x23] = (t & 7) << 5;
      reg[3] |= 0x80;
    }
  } acc;
  struct Gyro : RegisterBank {
    ConversionClock clock;
    Gyro() {
      define(0, 0x0f);
      define(0x0a, 0, 0, 0x80);
      define(0x0f, 0, 7);
      define(0x10, 0x80, 7);
      readOnly(2, 7);
    }
    void reset() override {
      RegisterBank::reset();
      clock = {};
    }
    void writeReg(byte a, byte v) override {
      if (a == 0x14 && v == 0xb6) {
        reset();
        return;
      }
      if (a >= 0x0f) clock.valid = false;
      RegisterBank::writeReg(a, v);
    }
    void update(const Sample &s) {
      static constexpr int hz[] = {2000, 2000, 1000, 400, 200, 100, 200, 100};
      if (!online || (reg[0x11] & 0xa0) || !clock.due(1000000 / hz[reg[0x10] & 7])) return;
      vectorLE(*this, 2, s.gx, s.gy, s.gz, 16.384f * (1 << min(4, int(reg[0x0f]))));
      reg[0x0a] |= 0x80;
    }
  } gyro;
  void attach(TwoWire &wire, byte a = 0x18, byte g = 0x68) {
    wire.attach(a, acc);
    wire.attach(g, gyro);
  }
  void update(const Sample &s) {
    acc.update(s);
    gyro.update(s);
  }
};

// Command protocol, not a sequential register bank. Use the datasheet's
// calibration example and invert first-order compensation at the sample time.
struct Ms5611 : Registers {
  std::array<uint16_t, 8> prom{0, 40127, 36924, 23317, 23282, 33464, 28312, 0};
  Sample current{};
  uint32_t started = 0, waitUs = 0, pending = 0;
  Ms5611() {
    uint16_t remainder = 0;
    for (int i = 0; i < 16; ++i) {
      remainder ^= (prom[i / 2] >> (i % 2 ? 0 : 8)) & 0xff;
      for (int j = 0; j < 8; ++j)
        remainder = (remainder << 1) ^ ((remainder & 0x8000) ? 0x3000 : 0);
    }
    prom[7] = (remainder >> 12) & 15;
  }
  void update(const Sample &s) { current = s; }
  bool transmit(const byte *data, size_t n, bool) override {
    if (!n) return true;
    if (n != 1) return false;
    const byte cmd = data[0];
    ++writes;
    if (cmd == 0x1e) {
      waitUs = 0;
      cursor = 0;
      return true;
    }
    if (cmd == 0 || (cmd >= 0xa0 && cmd <= 0xae && !(cmd & 1))) {
      cursor = cmd;
      return true;
    }
    if ((cmd & 0xe1) != 0x40 || (cmd & 15) > 8) return false;
    const uint32_t times[] = {600, 1170, 2280, 4540, 9040};
    waitUs = times[(cmd & 15) / 2];
    started = micros();
    cursor = cmd;
    const double dt = (current.temp - 20.) * 100. * 8388608. / prom[6];
    const double off = prom[2] * 65536. + prom[4] * dt / 128.;
    const double sens = prom[1] * 32768. + prom[3] * dt / 256.;
    pending =
        adc24((cmd & 16) ? prom[5] * 256. + dt : (current.pa * 32768. + off) * 2097152. / sens);
    return true;
  }
  size_t receive(byte *out, size_t n, bool) override {
    if (cursor >= 0xa0 && cursor <= 0xae && n == 2) {
      const auto c = prom[(cursor - 0xa0) / 2];
      out[0] = c >> 8;
      out[1] = c & 255;
      reads += 2;
      return 2;
    }
    if (cursor || n != 3 || !waitUs || micros() - started < waitUs) return 0;
    out[0] = pending >> 16;
    out[1] = pending >> 8;
    out[2] = pending;
    waitUs = 0;
    reads += 3;
    return 3;
  }
};

// The command and the PROM/ADC response share one chip-select window.
struct Ms5611Spi : SpiPeripheral {
  Ms5611 &sensor;
  std::array<byte, 3> response{};
  size_t pos = 0, size = 0;
  bool command = true;
  explicit Ms5611Spi(Ms5611 &sensor) : sensor(sensor) {}
  void start() override {
    command = true;
    pos = size = 0;
  }
  byte exchange(byte b) override {
    if (!sensor.online) return 0xff;
    if (command) {
      command = false;
      if (!sensor.transmit(&b, 1, false)) return 0xff;
      if (b == 0 || (b >= 0xa0 && b <= 0xae))
        size = sensor.receive(response.data(), b == 0 ? 3 : 2, true);
      return 0;
    }
    return pos < size ? response[pos++] : 0;
  }
  void finish() override {}
};
} // namespace uarc
