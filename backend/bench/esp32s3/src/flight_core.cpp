// Keep every firmware symbol, HAL shim and virtual pin inside this translation
// unit. No production main, wireless, command parser or I/O driver is linked.
#include <algorithm>
#include <math.h>
#include <stddef.h>
#include <string.h>
#ifdef UARC_OFFLINE
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#define FLIGHT_MC06_PWM_PIN 5
#endif
#include "protocol.h"

#define UARC_ISOLATED_CORE 1
#if FLIGHT_PHYSICAL_DEPLOY_OUTPUT || defined(FLIGHT_DEPLOY_OUTPUT_PIN)
#error "Physical outputs are forbidden in the UARC bench"
#endif
#define FLIGHT_PHYSICAL_DEPLOY_OUTPUT 0
#define FLIGHT_DEPLOY_OUTPUT_PIN (-1)
#define FLIGHT_ARM_PIN 41
#define FLIGHT_LAUNCH_WIRE_PIN 42

#ifdef UARC_VIRTUAL_DRIVERS
#include <FlightRig.h>
#include <Adafruit_BMP5xx.h>
#include <MPU9250.h>
static uarc::FlightSensors flightBus(Wire);
static uarc::FlightRig devices(flightBus);
#include "flight_selection.h"
#endif

namespace simulated {
#ifdef UARC_VIRTUAL_DRIVERS
// The controller still uses its isolated pins and output monitor. External
// drivers have their own Arduino clock and share the global virtual buses.
#include "../shim/Arduino.h"
#endif
#include "app_state.cpp"
#if __has_include("flight_guards.cpp")
#include "flight_guards.cpp"
#endif
#include "crc32.cpp"
#include "deploy.cpp"
#include "vertical_ekf.cpp"
#ifdef UARC_VIRTUAL_DRIVERS
#include "flight_sensors.inc"
#else
#include "sensors.cpp"
#endif
#include "state_machine.cpp"
#include "states/state_safe.cpp"
#include "states/state_calibrating.cpp"
#include "states/state_prearm.cpp"
#include "states/state_armed.cpp"
#include "states/state_launched.cpp"
#include "states/state_boost.cpp"
#include "states/state_coast.cpp"
#include "states/state_decelerated.cpp"
#include "states/state_deployed.cpp"
#include "states/state_descent.cpp"
#include "states/state_landed.cpp"
#include "states/state_recovery.cpp"
#include "tvc.cpp"
#include "flight_runtime.cpp"
#ifdef UARC_OFFLINE
#include "mc06_pwm.cpp"
#include "watchdog_health.cpp"
#include "persistent_store.cpp"
#endif

static_assert(!kPhysicalDeployOutputEnabled && pins::kDeployOutputPin < 0);
static_assert(kControlPeriodUs == 5000, "Recheck the bench clock for this revision");

void beginStatusRgb() {}
void serviceStatusRgb() {}
#ifndef UARC_OFFLINE
void beginMc06PwmInput() {}
void serviceMc06PwmInput() {}
void beginWatchdogHealth() {}
void markTaskAlive(uint32_t) {}
void beginPersistentStore() {}
void persistRecoveryCheckpoint() {}
bool restorePersistentRecoveryState() { return false; }
#endif
void requestSdCriticalFlush() {}
void requestSdRecheck() {}
bool isSdCardReady() { return false; }
bool beginSdLogger() { return false; }
void serviceSdLogger(bool) {}
void serviceUsbBenchCommands() {}
void beginWebUi() {}
void serviceWebUi() {}
}  // namespace simulated

void prepare() {
  simulated::beginFlightComputer();
  simulated::serviceNonCriticalBringup();
}

bool step(const Request &input, Reply &output) {
  using namespace simulated;
  static uint32_t expected = 0;
#ifdef UARC_OFFLINE
  if (input.flags > 2047 || ((input.flags & PWM_HIGH) && (input.flags & PWM_LOW))) return false;
#else
  if (input.flags > 3) return false;
#endif
  if (input.magic != 0x31435255 || input.seq != expected ||
      crc32Bytes(reinterpret_cast<const uint8_t *>(&input), offsetof(Request, crc)) != input.crc)
    return false;
  if (!isfinite(input.pressure_pa) || !isfinite(input.ax) || !isfinite(input.ay) ||
      !isfinite(input.az) || !isfinite(input.gx) || !isfinite(input.gy) || !isfinite(input.gz))
    return false;
  frame = input;
#ifdef UARC_OFFLINE
#ifdef UARC_VIRTUAL_DRIVERS
  uarc::nowUs = clock_us + ((input.flags & LATE_TICK) ? 25000 : kControlPeriodUs);
  if (!expected) {
    if (!selectFlightSensors()) return false;
    devices.attach(Wire);
    devices.setOnline(!(input.flags & NO_IMU), !(input.flags & NO_BARO));
  }
#endif
  // Read boot pins before the first control tick, including after a cold start.
  if (expected++ == 0) {
    // Inspect the previous checkpoint before boot can overwrite it.
    RecoveryRecord record;
    storeReady = prefs.begin("flight", false);
    nvs_at_boot = storeReady && prefs.getBytes("recovery", &record, sizeof(record))
        ? (readRecord(record) ? 1 : 2) : 0;
    storeReady = false;
    prepare();
#ifdef UARC_VIRTUAL_DRIVERS
    // Driver setup delays never advance the simulation clock. Do not silently
    // accept the firmware's raw-register fallback as a driver integration test.
    uarc::nowUs = (input.flags & LATE_TICK) ? 25000 : kControlPeriodUs;
    const auto required = flightBus.motion == uarc::Motion::Mpu9250 ?
        ImuDriver::MPU9250_LIB : ImuDriver::RAW_6AXIS;
    if ((devices.imuOnline && (!imuReady || activeImuDriver != required ||
                              activeMpuAddress != flightBus.imuAddress)) ||
        (devices.baroOnline && (!baroReady || activeBmpAddress != flightBus.baroAddress))) return false;
#endif
  }
  clock_us += (input.flags & LATE_TICK) ? 25000 : kControlPeriodUs;
#ifdef UARC_VIRTUAL_DRIVERS
  // Encode even the first sample after setup has written the sensor ranges.
  devices.sample(input.pressure_pa, input.ax, input.ay, input.az, input.gx, input.gy, input.gz,
                 !(input.flags & NO_IMU), !(input.flags & NO_BARO));
#endif
  if (input.flags & (PWM_HIGH | PWM_LOW)) {
    if (!pwm_edge) return false;
    const uint32_t width = (input.flags & PWM_HIGH) ? 1800 : 1200;
    clock_us -= width;
    pwm_level = simulated::HIGH;
    pwm_edge();
    clock_us += width;
    pwm_level = simulated::LOW;
    pwm_edge();
  }
  // Only model heartbeats here. No SD, Wi-Fi or actual scheduler runs.
  if (!(input.flags & LOGGER_STOP)) markTaskAlive(TASK_HEALTH_LOGGER);
  if (!(input.flags & WEB_STOP)) markTaskAlive(TASK_HEALTH_TELEMETRY);
#else
  clock_us = (++expected) * kControlPeriodUs;
#endif
  controlStep();
  if (output_attempted) return false;
  output = {0x31525255, input.seq, currentState, currentEventCode, currentDeployReason,
            deployDebug.executeCount, deployDebug.rejectCount, sensors.sensorStatus,
            sensors.baroSampleCount, 0, sensors.heightM, sensors.velocityMps,
            sensors.ekfAltitudeM, sensors.ekfVelocityMps,
#ifdef UARC_OFFLINE
            loopDtUs, loopOverrunCount, latchStatus(), deployDebug.lastRejectCode,
            watchdogHealthSatisfied(), nvs_writes, nvs_errors, nvs_at_boot,
            sensors.mc06PulseCount, sensors.ekfStatus,
#endif
            0};
  return true;
}

void seal(Reply &output) {
  output.crc = simulated::crc32Bytes(reinterpret_cast<const uint8_t *>(&output),
                                    offsetof(Reply, crc));
}
