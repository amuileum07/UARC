"""Explicit, reviewable experiments for a disposable PC-only controller build.

The original checkout and the builds intended for USB never use this function.
Fail on source drift rather than skipping a change or applying it twice.
"""

EDITS = {
    "include/app_config.h": [
        (
            "constexpr bool kEnableBenchInjection = true;",
            """constexpr bool kEnableBenchInjection = !FLIGHT_PHYSICAL_DEPLOY_OUTPUT;
static_assert(!kEnableBenchInjection || !FLIGHT_PHYSICAL_DEPLOY_OUTPUT);""",
        ),
        # Exercise the existing, normally disabled, restore path with fake NVS.
        (
            "constexpr bool kEnableNvsRecoveryRestore = false;",
            "constexpr bool kEnableNvsRecoveryRestore = true;",
        ),
    ],
    "src/vertical_ekf.cpp": [
        (
            "return -accelNavG.z * kGravityMps2 - kGravityMps2;",
            "return (accelNavG.z - 1.0f) * kGravityMps2;",
        ),
    ],
    # Experimental policy only. An independent override needs a mission decision.
    "src/deploy.cpp": [
        (
            '#include "watchdog_health.h"',
            '#include "watchdog_health.h"\n#include "pc_guards.h"',
        ),
        (
            "  currentDeployReason = reason;",
            """  if (!pc::acceptOnce()) {
    noteDeployRejected(pc::receipt() == pc::Receipt::Accepted
        ? DEPLOY_REJECT_ALREADY_COMPLETED : DEPLOY_REJECT_NO_AUTHORITY,
        reason, eventCode, requireAuthority);
    return;
  }
  currentDeployReason = reason;""",
        ),
        (
            "static_cast<int32_t>(millis() - launchDeployDueMs) >= 0) {",
            """static_cast<int32_t>(millis() - launchDeployDueMs) >= 0 &&
      (launchDeployTimerIsRecovery || pc::trend.timerAllowed(millis() - launchDeployDueMs))) {""",
        ),
        (
            "deploySweep(DEPLOY_REASON_MC06_PWM, EVENT_MC06_DEPLOY, false);",
            "deploySweep(DEPLOY_REASON_MC06_PWM, EVENT_MC06_DEPLOY, true);",
        ),
    ],
    "src/persistent_store.cpp": [
        (
            "  RecoveryRecord record;\n  if (!readRecord(record)) return false;",
            """  // Consult the receiver before a stale/missing controller checkpoint.
  // A corrupt receipt must never be treated as evidence of success.
  if (pc::receipt() == pc::Receipt::Accepted &&
      armRequestActive() && launchWireReleased()) {
    flightArmedLatched = flightStartedLatched = true;
    deployCommandedLatched = deployCompletedLatched = true;
    recoveredAfterLaunch = true;
    recoveryBootMode = RECOVERY_BOOT_AFTER_DEPLOY;
    currentState = STATE_DEPLOYED;
    currentEventCode = EVENT_RESET_RECOVERY;
    return true;
  }
  RecoveryRecord record;
  if (!readRecord(record)) return false;""",
        ),
    ],
    **{
        f"src/states/state_{state}.cpp": [
            (
                "sensors.velocityMps < -1.0f && millis() - launchTimeMs > 1000",
                "pc::trend.confirmed() && millis() - launchTimeMs > 1000",
            )
        ]
        for state in ("boost", "coast", "decelerated")
    },
    "src/states/state_deployed.cpp": [
        (
            "  auditPostDeployConditions();",
            """  auditPostDeployConditions();
  if (deployCompletedLatched && pc::trend.confirmed() && sensors.velocityMps < -1.0f) {
    pc::landing = {};
    currentState = STATE_DESCENT;
  }""",
        )
    ],
    "src/states/state_descent.cpp": [
        (
            "void handleDescentState() {\n}",
            """void handleDescentState() {
  if (pc::landing.settled()) {
    currentState = STATE_LANDED;
    currentEventCode = EVENT_LANDED;
  }
}""",
        )
    ],
    "src/states/state_armed.cpp": [
        (
            "void handleArmedState() {\n  if (!armRequestActive()) {",
            """void handleArmedState() {
  static bool previousRelease = false;
  if (!armRequestActive()) {
    previousRelease = false;""",
        ),
        (
            "if (wireVote) {\n    startFlight();\n  }",
            """// PC experiment: require two adjacent released samples.
  if (wireVote && previousRelease) {
    previousRelease = false;
    startFlight();
    return;
  }
  previousRelease = wireVote;""",
        ),
    ],
    "src/sensors.cpp": [
        (
            "  applyImuBodyFrameMapping(imuSample);",
            """  pc::imu.observe({imuSample.axG, imuSample.ayG, imuSample.azG,
                   imuSample.gxDps, imuSample.gyDps, imuSample.gzDps}, pc::pressure.changes >= 2);
  if (pc::imu.stuck) {
    imuUsableForEkf = false;
    imuRejectedThisCycle = true;
    return;
  }
  applyImuBodyFrameMapping(imuSample);""",
        ),
        (
            "  const float rawTemperatureC = bmp.temperature;",
            """  pc::pressure.observe({bmp.pressure}, pc::imu.changes >= 2);
  if (pc::pressure.stuck) {
    pc::trend.gap();
    return false;
  }
  const float rawTemperatureC = bmp.temperature;""",
        ),
        (
            "void markBaroReadFailed() {",
            "void markBaroReadFailed() {\n  pc::trend.gap();",
        ),
        (
            "  updateBaroRawVelocity(rawHeightM);",
            "  pc::trend.add(nowMs, rawHeightM);\n  updateBaroRawVelocity(rawHeightM);",
        ),
        # Keep the hard dual-read failure policy distinct from suspected freezes.
        (
            "  if (imuHealthy) status |= SENSOR_IMU1_OK;",
            "  if (imuHealthy && !pc::imu.stuck) status |= SENSOR_IMU1_OK;",
        ),
        (
            "  if (baroHealthy) status |= SENSOR_BARO_OK;",
            "  if (baroHealthy && !pc::pressure.stuck) status |= SENSOR_BARO_OK;",
        ),
        (
            "  if (!imuHealthy) faultStatus |= FAULT_IMU_PRIMARY_FAIL;",
            "  if (!imuHealthy || pc::imu.stuck) faultStatus |= FAULT_IMU_PRIMARY_FAIL;",
        ),
        (
            "  if (!baroHealthy) faultStatus |= FAULT_BARO_FAIL;",
            "  if (!baroHealthy || pc::pressure.stuck) faultStatus |= FAULT_BARO_FAIL;",
        ),
        # A low nonzero specific force by itself is not a failed read.
        (
            "sample.accelNormG >= kAccelNormFaultMinG &&",
            """(sample.accelNormG > 0.0f || gyroMaxDps > 0.0f) &&""",
        ),
        (
            "if (!imu.update()) return;",
            """if (!imu.update()) {
      incrementFaultCounter(imuFaultCount);
      imuRejectedThisCycle = true;
      imuUsableForEkf = false;
      return;
    }""",
        ),
        (
            "if (!readRawMpuSample(imuSample)) {",
            """if (!readRawMpuSample(imuSample)) {
      imuUsableForEkf = false;""",
        ),
        # Only initialization needs a gravity reference. Do not freeze the
        # entire EKF through ballistic flight once the attitude is initialized.
        (
            "if (!imuReadyForAttitude) {",
            "if (!imuReady || !imuUsableForEkf || !isfinite(sensors.accelNormG)) {",
        ),
    ],
    "src/watchdog_health.cpp": [
        (
            "void beginWatchdogHealth() {",
            """static uint32_t seenAtMs[4] = {};
void beginWatchdogHealth() {""",
        ),
        (
            "taskAliveMask |= bit;",
            """taskAliveMask |= bit;
  for (unsigned i = 0; i < 4; ++i)
    if (bit & (1u << i)) seenAtMs[i] = millis();""",
        ),
        (
            "return taskAliveMask;",
            """uint32_t fresh = taskAliveMask;
  const uint32_t now = millis();
  for (unsigned i = 0; i < 4; ++i)
    if (now - seenAtMs[i] >= kWatchdogTimeoutMs) fresh &= ~(1u << i);
  return fresh;""",
        ),
        (
            "return (taskAliveMask & kRequiredTaskHealthMask)",
            "return (currentTaskAliveMask() & kRequiredTaskHealthMask)",
        ),
    ],
}


def candidate_source(name: str, text: str) -> str:
    for before, after in EDITS.get(name, ()):
        if text.count(before) != 1:
            raise ValueError(f"Candidate does not match {name}. Review source changes.")
        text = text.replace(before, after)
    return text
