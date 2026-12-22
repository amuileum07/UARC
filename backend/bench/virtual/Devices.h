#pragma once
#include "SPI.h"

namespace uarc {
// Driver-facing register subset. The bench receives body-frame g, degrees/s
// and Pa. Match the board mapping and let the drivers perform their own reads.
struct Sensors {
  Registers imu, mag, baro;
  void attach(TwoWire &wire, byte mpuAddress=0x68, byte bmpAddress=0x47) {
    wire.attach(mpuAddress, imu);
    wire.attach(0x0c, mag);
    wire.attach(bmpAddress, baro);
    imu.reg[0x75] = 0x71;
    mag.reg[0x00] = 0x48;
    mag.reg[0x10] = mag.reg[0x11] = mag.reg[0x12] = 128;
    baro.reg[0x01] = 0x50;
    baro.reg[0x27] = 0x10;  // reset complete
    baro.reg[0x28] = 0x02;  // NVM ready
    baro.reg[0x37] = 0x80;
  }
  void setOnline(bool imuOk, bool baroOk) {
    imu.online = mag.online = imuOk;
    baro.online = baroOk;
  }
  static int16_t counts(float value, float scale) {
    return static_cast<int16_t>(std::lround(std::clamp(value * scale, -32768.f, 32767.f)));
  }
  void sample(float pa, float ax, float ay, float az, float gx, float gy, float gz,
              bool imuOk=true, bool baroOk=true) {
    setOnline(imuOk, baroOk);
    imu.reg[0x3a] = 1;
    mag.reg[0x02] = 1;
    const float accel = 16384.f / (1 << ((imu.reg[0x1c] >> 3) & 3));
    const float gyro = 32768.f / (250 << ((imu.reg[0x1b] >> 3) & 3));
    imu.set16be(0x3b, counts(ax, accel));
    imu.set16be(0x3d, counts(az, accel));
    imu.set16be(0x3f, counts(-ay, accel));
    imu.set16be(0x41, 1335);  // fixed ambient temperature, about 25 C
    imu.set16be(0x43, counts(gx, gyro));
    imu.set16be(0x45, counts(gz, gyro));
    imu.set16be(0x47, counts(-gy, gyro));
    baro.reg[0x27] = 0x11;  // startup complete and sample available
    baro.set24le(0x1d, 25u << 16);
    baro.set24le(0x20, static_cast<uint32_t>(std::lround(std::clamp(pa*64.f,0.f,16777215.f))));
  }
};
}  // namespace uarc
