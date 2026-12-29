#pragma once
#include "SensorProfiles.h"
#include "FlightSensors.h"

namespace uarc {
struct FlightRig {
  Sensors original;
  Mpu legacy{true};
  Mpu mpu6500{false, 0x70};
  Lsm6dsox lsm, dso32{true};
  Icm42688 icm;
  Bmi088 bmi;
  Bmp2 bmp280, bme280{true};
  Bmp3 bmp388{false}, bmp390;
  Lps22hh lps;
  Ms5611 ms;
  Ms5611Spi msSpi{ms};
  FlightSensors &driver;
  bool imuOnline = true, baroOnline = true;
  explicit FlightRig(FlightSensors &selection) : driver(selection) {}

  void attach(TwoWire &bus) {
    attachMotion(bus);
    attachPressure(bus);
  }
  void attachMotion(TwoWire &bus) {
    const byte a = driver.imuAddress;
    switch (driver.motion) {
    case Motion::Mpu9250:
      bus.attach(a, original.imu);
      bus.attach(0x0c, original.mag);
      break;
    case Motion::Mpu6050:
      bus.attach(a, legacy);
      break;
    case Motion::Mpu6500:
      bus.attach(a, mpu6500);
      break;
    case Motion::Lsm6dso32:
      bus.attach(a, dso32);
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
  }
  void attachPressure(TwoWire &bus) {
    const byte p = driver.baroAddress;
    switch (driver.barometer) {
    case Pressure::Bmp581:
      bus.attach(p, original.baro);
      break;
    case Pressure::Bmp280:
      bus.attach(p, bmp280);
      break;
    case Pressure::Bme280:
      bus.attach(p, bme280);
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

  // Some chips send one byte before the data. The BMI088 has two chip selects.
  void attachMotion(SPIClass &bus, byte cs, int gyroCs) {
    switch (driver.motion) {
    case Motion::Mpu9250:
      return bus.attach(cs, original.imu); // Its compass has no SPI of its own.
    case Motion::Mpu6050:
      return; // I2C only
    case Motion::Mpu6500:
      return bus.attach(cs, mpu6500);
    case Motion::Lsm6dso32:
      return bus.attach(cs, dso32);
    case Motion::Lsm6dsox:
      return bus.attach(cs, lsm);
    case Motion::Icm42688:
      return bus.attach(cs, icm);
    case Motion::Bmi088:
      bus.attach(cs, bmi.acc, 1);
      if (gyroCs >= 0) bus.attach(byte(gyroCs), bmi.gyro);
    }
  }
  void attachPressure(SPIClass &bus, byte cs) {
    switch (driver.barometer) {
    case Pressure::Bmp581:
      return bus.attach(cs, original.baro);
    case Pressure::Bmp280:
      return bus.attach(cs, bmp280, 0, 0x80);
    case Pressure::Bme280:
      return bus.attach(cs, bme280, 0, 0x80);
    case Pressure::Bmp388:
      return bus.attach(cs, bmp388, 1);
    case Pressure::Bmp390:
      return bus.attach(cs, bmp390, 1);
    case Pressure::Lps22hh:
      return bus.attach(cs, lps);
    case Pressure::Ms5611:
      return bus.attach(cs, msSpi);
    }
  }

  void setOnline(bool motion, bool pressure) {
    original.setOnline(motion, pressure);
    imuOnline = legacy.online = mpu6500.online = lsm.online = dso32.online = icm.online = bmi.acc.online = bmi.gyro.online = motion;
    baroOnline = bmp280.online = bme280.online = bmp388.online = bmp390.online = lps.online = ms.online = pressure;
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
    case Motion::Mpu6500:
      mpu6500.update(s);
      break;
    case Motion::Lsm6dso32:
      dso32.update(s);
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
    case Pressure::Bmp280:
      bmp280.update(s);
      break;
    case Pressure::Bme280:
      bme280.update(s);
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
