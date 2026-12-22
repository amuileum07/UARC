#pragma once
#include <stdint.h>
#ifdef UARC_OFFLINE
#ifdef ARDUINO
#error "Offline diagnostics cannot be built as a board image"
#endif
enum Fault : uint32_t {
  NO_IMU = 4, NO_BARO = 8, PWM_HIGH = 16, PWM_LOW = 32,
  LOGGER_STOP = 64, WEB_STOP = 128, STORE_FAIL = 256, LATE_TICK = 512,
  RECEIVER_FAIL = 1024
};
#endif

// Little-endian integers and IEEE-754 floats. CRC covers all preceding bytes.
struct Request {
  uint32_t magic, seq, flags;
  float pressure_pa, ax, ay, az, gx, gy, gz;
  uint32_t crc;
};
struct Reply {
  uint32_t magic, seq, state, event, reason, commands, rejected, sensor_status;
  uint32_t baro_samples, step_us;
  float height, velocity, ekf_height, ekf_velocity;
#ifdef UARC_OFFLINE
  uint32_t loop_us, overruns, latch, rejected_code, watchdog_ok, nvs_writes,
      nvs_errors, nvs_at_boot, pwm_count, ekf_status;
#endif
  uint32_t crc;
};
#ifdef UARC_OFFLINE
static_assert(sizeof(Request) == 44 && sizeof(Reply) == 100, "Unexpected offline ABI");
#else
static_assert(sizeof(Request) == 44 && sizeof(Reply) == 60, "Unexpected ABI");
#endif
void prepare();
bool step(const Request &input, Reply &output);
void seal(Reply &output);
