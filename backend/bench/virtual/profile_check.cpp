#include "SensorProfiles.h"
#include <iostream>
#include <vector>

using namespace uarc;
#define CHECK(expr)                                                                                \
  do {                                                                                             \
    if (!(expr)) throw std::runtime_error(#expr);                                                  \
  } while (0)

static byte command(byte addr, byte cmd, int value = -1) {
  Wire.beginTransmission(addr);
  Wire.write(cmd);
  if (value >= 0) Wire.write(byte(value));
  return Wire.endTransmission();
}
static int readAt(byte addr, byte reg, int n = 1, bool le = false) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  CHECK(Wire.endTransmission(false) == 0);
  CHECK(Wire.requestFrom(addr, n) == size_t(n));
  int v = 0;
  for (int i = 0; i < n; ++i) v |= Wire.read() << (8 * (le ? i : n - i - 1));
  return v;
}

static void motion(Sample s) {
  Mpu mpu(true);
  Wire.attach(0x68, mpu);
  Mpu collision;
  bool rejected = false;
  try {
    Wire.attach(0x68, collision);
  } catch (const std::invalid_argument &) {
    rejected = true;
  }
  CHECK(rejected);
  command(0x68, 0x75, 1);
  CHECK(readAt(0x68, 0x75) == 0x68);
  mpu.update(s);
  CHECK(readAt(0x68, 0x3a) == 0);
  command(0x68, 0x6b, 0);
  command(0x68, 0x1a, 1);
  command(0x68, 0x19, 4);
  nowUs = UINT32_MAX - 2000;
  mpu.update(s);
  CHECK(readAt(0x68, 0x3a) == 1 && readAt(0x68, 0x3a) == 0);
  command(0x68, 0x3b, 0);
  CHECK(readAt(0x68, 0x3b, 2) == 16384);
  delayMicroseconds(4999);
  mpu.update(s);
  CHECK(readAt(0x68, 0x3a) == 0);
  delayMicroseconds(1);
  mpu.update(s);
  CHECK(readAt(0x68, 0x3a) == 1);
  command(0x68, 0x6b, 0x80);
  CHECK(readAt(0x68, 0x6b) == 0x40 && readAt(0x68, 0x19) == 0);
  Wire.detach(0x68);
  Wire.attach(0x68, collision);
  CHECK(readAt(0x68, 0x75) == 0x71);
  command(0x68, 0x1c, 0x18);
  collision.update(s);
  CHECK(readAt(0x68, 0x3b, 2) == 2048);
  Wire.detach(0x68);

  Ak8963 mag;
  Wire.attach(0x0c, mag);
  command(0x0c, 0x0a, 0x16);
  mag.update(s);
  CHECK(readAt(0x0c, 2) == 1 && readAt(0x0c, 3, 2, true) == 100);
  delay(10);
  mag.update(s);
  CHECK(readAt(0x0c, 2) == 3 && readAt(0x0c, 9) == 16 && !readAt(0x0c, 2));
  Wire.detach(0x0c);

  Lsm6dsox st;
  Wire.attach(0x6a, st);
  CHECK(readAt(0x6a, 15) == 0x6c);
  command(0x6a, 0x10, 0x40);
  command(0x6a, 0x11, 0x40);
  st.update(s);
  CHECK(readAt(0x6a, 0x1e) == 7 && readAt(0x6a, 0x28, 2, true) == 16393);
  CHECK(readAt(0x6a, 0x22, 2, true) == 1000);
  readAt(0x6a, 0x2d);
  CHECK(readAt(0x6a, 0x1e) == 6);
  command(0x6a, 0x12, 1);
  CHECK(!readAt(0x6a, 0x1e));
  Wire.detach(0x6a);

  Mpu later(false, 0x70);
  Wire.attach(0x68, later);
  CHECK(readAt(0x68, 0x75) == 0x70);
  Wire.detach(0x68);
  Lsm6dsox dso32(true);
  Wire.attach(0x6a, dso32);
  command(0x6a, 0x10, 0x44);
  dso32.update(s);
  CHECK(readAt(0x6a, 15) == 0x6c && readAt(0x6a, 0x28, 2, true) == 1025);
  Wire.detach(0x6a);

  Icm42688 icm;
  Wire.attach(0x68, icm);
  CHECK(readAt(0x68, 0x75) == 0x47 && readAt(0x68, 0x2d) == 16);
  command(0x68, 0x76, 1);
  command(0x68, 0x4e, 31);
  command(0x68, 0x76, 0);
  CHECK(readAt(0x68, 0x4e) == 0);
  command(0x68, 0x4e, 15);
  icm.update(s);
  CHECK(readAt(0x68, 0x1f, 2) == 2048 && readAt(0x68, 0x25, 2) == 143);
  CHECK(readAt(0x68, 0x2d) == 8 && !readAt(0x68, 0x2d));
  Wire.detach(0x68);

  Bmi088 bmi;
  bmi.attach(Wire);
  CHECK(readAt(0x18, 0) == 0x1e && readAt(0x68, 0) == 0x0f);
  command(0x18, 0x7c, 0);
  command(0x18, 0x7d, 4);
  command(0x18, 0x41, 0);
  bmi.update(s);
  CHECK(readAt(0x18, 0x12, 2, true) == 10923 && readAt(0x68, 2, 2, true) == 143);
  SPI.attach(9, bmi.acc, 1);
  digitalWrite(9, LOW);
  SPI.transfer(0x80);
  CHECK(SPI.transfer(0) == 0 && SPI.transfer(0) == 0x1e);
  digitalWrite(9, HIGH);
  SPI.detach(9);
  Wire.detach(0x18);
  Wire.detach(0x68);
}

static void pressure(Sample s) {
  Bmp581 bmp;
  Wire.attach(0x47, bmp);
  CHECK(readAt(0x47, 0x27) == 16 && readAt(0x47, 0x27) == 0);
  command(0x47, 0x36, 0x40);
  command(0x47, 0x37, 0x82);
  bmp.update(s);
  CHECK(readAt(0x47, 0x37) == 0x80 && readAt(0x47, 0x27) == 1);
  CHECK(readAt(0x47, 0x20, 3, true) == 6400000);
  delay(100);
  bmp.update(s);
  CHECK(!readAt(0x47, 0x27));
  Wire.detach(0x47);
  // Worked example of the BMP280 data sheet, section 3.12.
  CHECK(std::abs(Bmp2::fine(519888) / 5120 - 25.08) < 0.005);
  CHECK(std::abs(Bmp2::pressure(415148, Bmp2::fine(519888)) - 100653.27) < 0.01);
  for (bool humid : {false, true}) {
    Bmp2 b(humid);
    Wire.attach(0x76, b);
    CHECK(readAt(0x76, 0xd0) == (humid ? 0x60 : 0x58) && readAt(0x76, 0x88, 2, true) == 27504);
    b.update(s);
    CHECK(readAt(0x76, 0xf7, 3) == 0x800000);
    command(0x76, 0xf4, 0x2d); // One forced measurement, pressure x4.
    b.update(s);
    CHECK(readAt(0x76, 0xf4) == 0x2c);
    const int first = readAt(0x76, 0xf7, 3) >> 4;
    const double heat = Bmp2::fine(readAt(0x76, 0xfa, 3) >> 4);
    CHECK(std::abs(heat / 5120 - 20) < 0.01 && std::abs(Bmp2::pressure(first, heat) - 100000) < 0.2);
    // A coefficient of 16 passes one sixteenth of a step.
    command(0x76, 0xf5, 0x10);
    command(0x76, 0xf4, 0x2f);
    Sample low = s;
    low.pa = 90000;
    delayMicroseconds(12000);
    b.update(low);
    const double after = Bmp2::pressure(readAt(0x76, 0xf7, 3) >> 4, heat);
    CHECK(std::abs(after - (100000 - 10000 / 16.)) < 5);
    delayMicroseconds(11999); // 11.5 ms to measure and 0.5 ms of standby.
    b.update(low);
    CHECK(std::abs(Bmp2::pressure(readAt(0x76, 0xf7, 3) >> 4, heat) - after) < 0.01);
    command(0x76, 0xe0, 0xb6);
    CHECK(!readAt(0x76, 0xf4) && readAt(0x76, 0x8e, 2, true) == 36477);
    Wire.detach(0x76);
  }
  for (bool is390 : {false, true}) {
    Bmp3 b(is390);
    Wire.attach(0x76, b);
    CHECK(readAt(0x76, 0) == (is390 ? 0x60 : 0x50));
    command(0x76, 0x1b, 0x33);
    b.update(s);
    CHECK(readAt(0x76, 3) == 0x70);
    CHECK(readAt(0x76, 4, 3, true) == 12800000 && readAt(0x76, 3) == 0x50);
    CHECK(readAt(0x76, 7, 3, true) == 7055360 && readAt(0x76, 3) == 0x10);
    command(0x76, 0x7e, 0xb6);
    CHECK(!readAt(0x76, 0x1b) && readAt(0x76, 0x31, 2, true) == 25000);
    Wire.detach(0x76);
  }
  Lps22hh st;
  Wire.attach(0x5c, st);
  CHECK(readAt(0x5c, 15) == 0xb3);
  command(0x5c, 0x10, 0x50);
  st.update(s);
  CHECK(readAt(0x5c, 0x27) == 3 && readAt(0x5c, 0x28, 3, true) == 4096000);
  CHECK(readAt(0x5c, 0x27) == 2 && readAt(0x5c, 0x2b, 2, true) == 2000);
  CHECK(!readAt(0x5c, 0x27));
  Wire.detach(0x5c);
  Ms5611 ms;
  Wire.attach(0x77, ms);
  ms.update(s);
  CHECK(command(0x77, 0x49) == 3 && readAt(0x77, 0xa2, 2) == 40127);
  CHECK(!command(0x77, 0x48));
  delayMicroseconds(9039);
  command(0x77, 0);
  CHECK(!Wire.requestFrom(0x77, 3));
  delayMicroseconds(1);
  const int d1 = readAt(0x77, 0, 3);
  CHECK(!Wire.requestFrom(0x77, 3));
  command(0x77, 0x58);
  delay(10);
  CHECK(readAt(0x77, 0, 3) == 33464 * 256);
  CHECK(std::abs((d1 * 40127. / 64 - 36924. * 65536) / 32768 - 100000) < 1);
  command(0x77, 0x48);
  command(0x77, 0x1e);
  delay(10);
  CHECK(!Wire.requestFrom(0x77, 3));
  Wire.detach(0x77);
  Ms5611Spi spi(ms);
  SPI.attach(8, spi);
  auto transfer = [](byte cmd, int n) {
    digitalWrite(8, LOW);
    SPI.transfer(cmd);
    int result = 0;
    while (n--) result = (result << 8) | SPI.transfer(0);
    digitalWrite(8, HIGH);
    return result;
  };
  CHECK(transfer(0xa2, 2) == 40127);
  transfer(0x48, 0);
  CHECK(!transfer(0, 3));
  delay(10);
  CHECK(transfer(0, 3) == d1);
  SPI.detach(8);
}

// Compare decoded bus values with the pre-quantization samples. Use each
// device on its own bus in turn, including parts sharing the same address.
static void replay(const std::vector<Sample> &trace) {
  auto motionTrace = [&](const char *model, auto &part, byte accel, byte gyro, double accScale,
                         double gyroScale, bool little, byte accAddress = 0x68,
                         byte gyroAddress = 0x68) {
    size_t clips = 0;
    for (size_t i = 0; i < trace.size(); ++i) {
      nowUs = uint32_t(i * 5000);
      const auto &s = trace[i];
      part.update(s);
      const double values[] = {s.ax, s.ay, s.az, s.gx, s.gy, s.gz};
      for (int j = 0; j < 6; ++j) {
        const double raw = values[j] * (j < 3 ? accScale : gyroScale);
        const int v = readAt(j < 3 ? accAddress : gyroAddress, (j < 3 ? accel : gyro) + 2 * (j % 3),
                             2, little);
        const int decoded = v < 32768 ? v : v - 65536;
        if (raw > 32767 || raw < -32768) ++clips;
        CHECK(std::abs(std::clamp(raw, -32768., 32767.) - decoded) < 0.51);
      }
    }
    std::cout << model << ' ' << trace.size() << ' ' << clips << " -\n";
    Wire.detach(gyroAddress);
    if (accAddress != gyroAddress) Wire.detach(accAddress);
  };
  for (bool legacy : {true, false}) {
    Mpu mpu(legacy);
    Wire.attach(0x68, mpu);
    command(0x68, 0x6b, 1);
    command(0x68, 0x1b, 0x18);
    command(0x68, 0x1c, 0x18);
    motionTrace(legacy ? "MPU-6050" : "MPU-9250", mpu, 0x3b, 0x43, 2048, 16.384, false);
  }
  Mpu mpu6500(false, 0x70);
  Wire.attach(0x68, mpu6500);
  command(0x68, 0x6b, 1);
  command(0x68, 0x1b, 0x18);
  command(0x68, 0x1c, 0x18);
  motionTrace("MPU-6500", mpu6500, 0x3b, 0x43, 2048, 16.384, false);
  Icm42688 icm;
  Wire.attach(0x68, icm);
  command(0x68, 0x4e, 15);
  motionTrace("ICM-42688-P", icm, 0x1f, 0x25, 2048, 16.384, false);
  Lsm6dsox lsm;
  Wire.attach(0x6a, lsm);
  command(0x6a, 0x10, 0x54);
  command(0x6a, 0x11, 0x5c);
  motionTrace("LSM6DSOX", lsm, 0x28, 0x22, 1000 / 0.488, 1000 / 70., true, 0x6a, 0x6a);
  Lsm6dsox dso32(true);
  Wire.attach(0x6a, dso32);
  command(0x6a, 0x10, 0x54);
  command(0x6a, 0x11, 0x5c);
  motionTrace("LSM6DSO32", dso32, 0x28, 0x22, 1000 / 0.976, 1000 / 70., true, 0x6a, 0x6a);
  Bmi088 bmi;
  bmi.attach(Wire);
  command(0x18, 0x7c, 0);
  command(0x18, 0x7d, 4);
  command(0x18, 0x40, 0xa9);
  command(0x18, 0x41, 3);
  motionTrace("BMI088", bmi, 0x12, 2, 32768. / 24, 16.384, true, 0x18);

  auto baroTrace = [&](const char *model, byte address, auto &part, auto decode,
                       double step = 0.05) {
    double peak = 0;
    for (size_t i = 0; i < trace.size(); ++i) {
      nowUs = uint32_t(i * 5000);
      part.update(trace[i]);
      const double error = std::abs(decode() - trace[i].pa);
      CHECK(error <= step);
      peak = std::max(peak, error);
    }
    std::cout << model << ' ' << trace.size() << " - " << peak << '\n';
    Wire.detach(address);
  };
  for (bool humid : {false, true}) {
    Bmp2 bmp(humid);
    Wire.attach(0x76, bmp);
    command(0x76, 0xf4, 0x27); // Pressure x1 finishes in 5.5 ms.
    baroTrace(humid ? "BME280" : "BMP280", 0x76, bmp, [&] {
      // The part is slower than the trace. Restart it for every sample.
      const double pa = Bmp2::pressure(readAt(0x76, 0xf7, 3) >> 4,
                                       Bmp2::fine(readAt(0x76, 0xfa, 3) >> 4));
      command(0x76, 0xf4, 0x27);
      return pa;
    }, 0.2);
  }
  for (bool newer : {false, true}) {
    Bmp3 bmp(newer);
    Wire.attach(0x76, bmp);
    command(0x76, 0x1b, 0x33);
    baroTrace(newer ? "BMP390" : "BMP388", 0x76, bmp, [] {
      CHECK((readAt(0x76, 3) & 0x20) != 0);
      return readAt(0x76, 4, 3, true) / 128.;
    });
  }
  Bmp581 bmp;
  Wire.attach(0x47, bmp);
  command(0x47, 0x36, 0x40);
  command(0x47, 0x37, 0x81);
  baroTrace("BMP581", 0x47, bmp, [] {
    CHECK(readAt(0x47, 0x27) & 1);
    return readAt(0x47, 0x20, 3, true) / 64.;
  });
  Lps22hh lps;
  Wire.attach(0x5c, lps);
  command(0x5c, 0x10, 0x70);
  baroTrace("LPS22HH", 0x5c, lps, [] {
    CHECK(readAt(0x5c, 0x27) & 1);
    return readAt(0x5c, 0x28, 3, true) / 40.96;
  });
  Ms5611 ms;
  Wire.attach(0x77, ms);
  double c[7] = {};
  for (int i = 1; i <= 6; ++i) c[i] = readAt(0x77, 0xa0 + 2 * i, 2);
  baroTrace("MS5611-01BA03", 0x77, ms, [&] {
    command(0x77, 0x54);
    delayMicroseconds(2280);
    const double dt = readAt(0x77, 0, 3) - c[5] * 256.;
    command(0x77, 0x44);
    delayMicroseconds(2280);
    const double d1 = readAt(0x77, 0, 3);
    const double off = c[2] * 65536. + c[4] * dt / 128.;
    const double sens = c[1] * 32768. + c[3] * dt / 256.;
    return (d1 * sens / 2097152. - off) / 32768.;
  });
}

int main() try {
  RegisterBank bank;
  bank.define(0x20, 0xc0, 0x0f, 0x40, 0x80);
  bank.writeReg(0x20, 0x92);
  CHECK(bank.readReg(0x20) == 0x42 && bank.readReg(0x20) == 2);
  SPI.attach(4, bank);
  SPI.attach(5, bank);
  SPI.select(4, false);
  bool collision = false;
  try {
    SPI.select(5, false);
  } catch (const std::logic_error &) {
    collision = true;
  }
  CHECK(collision);
  SPI.detach(4);
  SPI.detach(5);
  Sample s;
  s.ax = 1;
  s.gx = 8.75;
  s.mx = 15;
  s.pa = 100000;
  s.temp = 20;
  motion(s);
  pressure(s);
  s = Sample{};
  std::vector<Sample> trace;
  while (std::cin >> s.pa) {
    CHECK(std::cin >> s.ax >> s.ay >> s.az >> s.gx >> s.gy >> s.gz);
    trace.push_back(s);
  }
  CHECK(std::cin.eof() && !trace.empty());
  replay(trace);
} catch (const std::exception &e) {
  std::cerr << "Sensor check failed: " << e.what() << '\n';
  return 1;
}
