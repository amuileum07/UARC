#pragma once
// Invert the fixed board-to-body mapping in sensors.cpp before the firmware
// consumes the simulated specific force (g) and angular rates (degrees/s).
constexpr int MPU9250_WHOAMI_DEFAULT_VALUE = 0x71;
constexpr int MPU9255_WHOAMI_DEFAULT_VALUE = 0x73, MPU6500_WHOAMI_DEFAULT_VALUE = 0x70;
enum { WHO_AM_I_MPU9250, PWR_MGMT_1, PWR_MGMT_2, SMPLRT_DIV, MPU_CONFIG,
       GYRO_CONFIG, ACCEL_CONFIG, ACCEL_CONFIG2, INT_ENABLE, ACCEL_XOUT_H };
enum class ACCEL_FS_SEL { A16G };
enum class GYRO_FS_SEL { G2000DPS };
enum class GYRO_DLPF_CFG { DLPF_92HZ };
enum class ACCEL_DLPF_CFG { DLPF_99HZ };
struct MPU9250Setting {
  ACCEL_FS_SEL accel_fs_sel;
  GYRO_FS_SEL gyro_fs_sel;
  GYRO_DLPF_CFG gyro_dlpf_cfg;
  ACCEL_DLPF_CFG accel_dlpf_cfg;
};
struct MPU9250 {
  template<class Bus> bool setup(int, MPU9250Setting, Bus &) { return true; }
  void ahrs(bool) {}
  bool update() {
#ifdef UARC_OFFLINE
    return !(frame.flags & NO_IMU);
#else
    return true;
#endif
  }
  float getAccX() { return frame.ax; }
  float getAccY() { return frame.az; }
  float getAccZ() { return -frame.ay; }
  float getGyroX() { return frame.gx; }
  float getGyroY() { return frame.gz; }
  float getGyroZ() { return -frame.gy; }
  float getMagX() { return 0; }
  float getMagY() { return 0; }
  float getMagZ() { return 0; }
  float getTemperature() { return 25; }
};
