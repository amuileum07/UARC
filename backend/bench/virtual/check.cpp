#include <Adafruit_BMP5xx.h>
#include <MPU9250.h>
#include "Devices.h"
#include <cstdio>
#include <cstdlib>

#define CHECK(condition) do { if (!(condition)) { \
  std::fprintf(stderr, "Failed at line %d: %s\n", __LINE__, #condition); \
  return EXIT_FAILURE; \
} } while (false)

int main() {
  uarc::Sensors sensor;
  sensor.attach(Wire);
  Wire.begin();
  Wire.setClock(400000);
  Wire.beginTransmission(0x69);
  CHECK(Wire.endTransmission() == 2);
  Wire.beginTransmission(0x68);
  Wire.write(0x75);
  CHECK(Wire.endTransmission(false) == 0);
  CHECK(Wire.requestFrom(0x68, 1) == 1 && Wire.peek() == 0x71);
  CHECK(Wire.read() == 0x71 && Wire.read() == -1);
  Wire.beginTransmission(0x68);
  for (int i = 0; i < 128; ++i) CHECK(Wire.write(1) == 1);
  CHECK(Wire.write(2) == 0 && Wire.endTransmission() == 1);

  MPU9250 imu;
  MPU9250Setting settings;
  settings.accel_fs_sel = ACCEL_FS_SEL::A16G;
  settings.gyro_fs_sel = GYRO_FS_SEL::G2000DPS;
  CHECK(imu.setup(0x68, settings, Wire));
  imu.ahrs(false);
  CHECK((sensor.imu.reg[0x1c] & 0x18) == 0x18);
  CHECK((sensor.imu.reg[0x1b] & 0x18) == 0x18);
  Adafruit_BMP5xx bmp;
  CHECK(bmp.begin(0x47, &Wire));
  sensor.sample(99321.25f, 0.75f, -0.5f, 1.25f, -125, 250, 500);
  CHECK(imu.update() && bmp.performReading());
  CHECK(imu.getAccX() == 0.75f && imu.getAccY() == 1.25f && imu.getAccZ() == 0.5f);
  CHECK(imu.getGyroX() == -125 && imu.getGyroY() == 500 && imu.getGyroZ() == -250);
  CHECK(std::abs(bmp.pressure * 100 - 99321.25) < 0.02 && bmp.temperature == 25);
  const float pressure = bmp.pressure * 100;
  sensor.setOnline(false, false);
  CHECK(!imu.update() && !bmp.performReading());
  CHECK(Wire.requestFrom(0x68, 1) == 0 && Wire.available() == 0);
  sensor.sample(100000, 25, -24, -20, -3000, 0, 0);
  CHECK(imu.update() && bmp.performReading());
  CHECK(imu.getAccX() > 15.99f && imu.getAccX() < 16 && imu.getAccY() == -16);
  CHECK(imu.getGyroX() == -2000 && bmp.pressure == 1000);

  // A second barometer on a separate chip select exercises BusIO's SPI path.
  uarc::Sensors other;
  other.attach(Wire1);
  SPI.attach(10, other.baro);
  Adafruit_BMP5xx spiBmp;
  CHECK(spiBmp.begin(10, &SPI));
  other.sample(98765.5f, 0, 0, 1, 0, 0, 0);
  CHECK(spiBmp.performReading());
  CHECK(std::abs(spiBmp.pressure * 100 - 98765.5) < 0.02);
  CHECK(bmp.performReading() && bmp.pressure == 1000);
  CHECK(SPI.transfer(0xff) == 0xff);
  CHECK(other.baro.reads > 0 && other.baro.writes > 0);

  Serial1.begin(115200);
  Serial2.begin(9600);
  const byte packet[] = {0x7e, 0, 0xff, 0x0a, 0x7d, 0x11, 0x13};
  byte data[sizeof(packet)]{};
  CHECK(Serial1.inject(packet, sizeof(packet)) == sizeof(packet));
  CHECK(Serial2.available() == 0 && Serial1.peek() == 0x7e);
  CHECK(Serial1.readBytes(data, sizeof(data)) == sizeof(data) && Serial1.read() == -1);
  CHECK(Serial2.write(data, sizeof(data)) == sizeof(data));
  CHECK(Serial2.drain(data, sizeof(data)) == sizeof(data));
  CHECK(std::memcmp(packet, data, sizeof(packet)) == 0);
  CHECK(Serial2.println("OK") == 4 && Serial2.drain(data, sizeof(data)) == 4);
  CHECK(std::memcmp("OK\r\n", data, 4) == 0);
  Serial1.end();
  CHECK(!Serial1 && Serial1.write(1) == 0);
  std::printf("{\"imu_bytes_read\":%zu,\"i2c_pressure_pa\":%.2f,"
              "\"spi_pressure_pa\":%.2f,\"uart_bytes\":%zu,\"i2c_nacks\":%zu}\n",
              sensor.imu.reads, pressure, spiBmp.pressure * 100, sizeof(packet), Wire.nacks);
}
