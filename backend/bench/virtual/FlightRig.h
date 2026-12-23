#pragma once
#include "SensorProfiles.h"
#include "FlightSensors.h"

namespace uarc {
struct FlightRig {
  Sensors original;
  Mpu legacy{true};
  Lsm6dsox lsm;
  Icm42688 icm;
  Bmi088 bmi;
  Bmp3 bmp388{false}, bmp390;
  Lps22hh lps;
  Ms5611 ms;
  FlightSensors &driver;
  bool imuOnline = true, baroOnline = true;
  explicit FlightRig(FlightSensors &selection) : driver(selection) {}

  void attach(TwoWire &bus) {
    const byte a = driver.imuAddress, p = driver.baroAddress;
    switch (driver.motion) {
    case Motion::Mpu9250:
      bus.attach(a, original.imu);
      bus.attach(0x0c, original.mag);
      break;
    case Motion::Mpu6050:
      bus.attach(a, legacy);
      break;
    case Motion::Lsm6dsox:
      bus.attach(a, lsm);
      break;
    case Motion::Icm42688:
      bus.attach(a, icm);
      break;
    case Motion::Bmi088:
      bmi.attach(bus, a, driver.gyroAddress);
      break;
    }
    switch (driver.barometer) {
    case Pressure::Bmp581:
      bus.attach(p, original.baro);
      break;
    case Pressure::Bmp388:
      bus.attach(p, bmp388);
      break;
    case Pressure::Bmp390:
      bus.attach(p, bmp390);
      break;
    case Pressure::Lps22hh:
      bus.attach(p, lps);
      break;
    case Pressure::Ms5611:
      bus.attach(p, ms);
      break;
    }
  }

  void setOnline(bool motion, bool pressure) {
    original.setOnline(motion, pressure);
    imuOnline = legacy.online = lsm.online = icm.online = bmi.acc.online = bmi.gyro.online = motion;
    baroOnline = bmp388.online = bmp390.online = lps.online = ms.online = pressure;
  }

  void sample(float pa, float ax, float ay, float az, float gx, float gy, float gz, bool motion,
              bool pressure) {
    setOnline(motion, pressure);
    Sample s{ax, az, -ay, gx, gz, -gy};
    s.pa = pa;
    switch (driver.motion) {
    case Motion::Mpu9250:
      original.imu.update(s);
      original.mag.update(s);
      break;
    case Motion::Mpu6050:
      legacy.update(s);
      break;
    case Motion::Lsm6dsox:
      lsm.update(s);
      break;
    case Motion::Icm42688:
      icm.update(s);
      break;
    case Motion::Bmi088:
      bmi.update(s);
      break;
    }
    switch (driver.barometer) {
    case Pressure::Bmp581:
      original.baro.update(s);
      break;
    case Pressure::Bmp388:
      bmp388.update(s);
      break;
    case Pressure::Bmp390:
      bmp390.update(s);
      break;
    case Pressure::Lps22hh:
      lps.update(s);
      break;
    case Pressure::Ms5611:
      ms.update(s);
      break;
    }
  }
};
} // namespace uarc
