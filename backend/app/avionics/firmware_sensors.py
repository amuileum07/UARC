"""Select a supported physical sensor pair for a staged FLIGHT_SINGLE source."""

from dataclasses import dataclass

from app.schemas import SensorSuite

MOTION = {
    "mpu-9250": ("Mpu9250", 0x68),
    "mpu-6050": ("Mpu6050", 0x68),
    "mpu-6500": ("Mpu6500", 0x68),
    "icm-42688-p": ("Icm42688", 0x68),
    "lsm6dsox": ("Lsm6dsox", 0x6A),
    "lsm6dso32": ("Lsm6dso32", 0x6A),
    "bmi088": ("Bmi088", 0x18),
}
PRESSURE = {
    "bmp581": ("Bmp581", 0x47),
    "bmp280": ("Bmp280", 0x76),
    "bme280": ("Bme280", 0x76),
    "bmp388": ("Bmp388", 0x76),
    "bmp390": ("Bmp390", 0x76),
    "lps22hh": ("Lps22hh", 0x5C),
    "ms5611-01ba03": ("Ms5611", 0x77),
}


@dataclass(frozen=True)
class SensorPair:
    motion: str = "mpu-9250"
    pressure: str = "bmp581"

    def __post_init__(self):
        if self.motion not in MOTION or self.pressure not in PRESSURE:
            raise ValueError("Unsupported firmware sensor selection.")

    @classmethod
    def from_suite(cls, suite: SensorSuite | None):
        if suite is None:
            return cls()
        ids = {
            s.preset_id
            for s in (suite.accelerometer, suite.gyroscope)
            if s and s.preset_id
        }
        if len(ids) > 1:
            raise ValueError(
                "The flight firmware requires one matching accelerometer and gyro model."
            )
        pressure = suite.barometer and suite.barometer.preset_id
        return cls(next(iter(ids), "mpu-9250"), pressure or "bmp581")

    def selection(self) -> str:
        model, addr = MOTION[self.motion]
        baro, pa = PRESSURE[self.pressure]
        return f"""flightBus.motion = uarc::Motion::{model};
  flightBus.imuAddress = {addr};
  flightBus.barometer = uarc::Pressure::{baro};
  flightBus.baroAddress = {pa};"""


# The adapter can be applied after candidate_source or to an unmodified tree.
# Both variants keep the flight code's calibration, mounting and EKF path.
EDITS = (
    (
        "void beginImu() {",
        """void beginImu() {
  if (flightBus.customMotion()) {
    imuReady = flightBus.beginMotion();
    activeImuDriver = imuReady ? ImuDriver::RAW_6AXIS : ImuDriver::NONE;
    activeMpuAddress = sensors.imuAddress = flightBus.imuAddress;
    activeImuWhoami = sensors.imuWhoami = imuReady ? flightBus.identity() : 0;
    sensors.imuDriver = static_cast<uint8_t>(activeImuDriver);
    sensors.sensorWhoamiDebug = uint16_t(activeMpuAddress) << 8 | activeImuWhoami;
    setSensorDebugBit(SENSOR_DBG_IMU1_WHOAMI_OK, imuReady);
    return;
  }""",
    ),
    (
        "bool readRawMpuSample(ImuSample &sample) {",
        """bool readRawMpuSample(ImuSample &sample) {
  if (flightBus.customMotion()) return flightBus.readMotion(sample);""",
    ),
    (
        "void beginBaro() {",
        """void beginBaro() {
  if (flightBus.customPressure()) {
    activeBmpAddress = flightBus.baroAddress;
    baroReady = flightBus.beginPressure();
    return;
  }""",
    ),
    (
        "bool readBaroIfDue() {",
        """bool readBaroIfDue() {
  if (baroReady && flightBus.customPressure()) flightBus.servicePressure(micros());""",
    ),
    (
        "if (!bmp.performReading()) {",
        """if (!(flightBus.customPressure()
          ? flightBus.readPressure(bmp.pressure, bmp.temperature)
          : bmp.performReading())) {""",
    ),
)


def adapt_sensors(text: str, pair: SensorPair | None = None) -> str:
    for original, replacement in EDITS:
        if text.count(original) != 1:
            raise ValueError(f"Review changed flight sensor source near {original}")
        text = text.replace(original, replacement)
    if pair is not None:
        if text.count("void beginSensors() {") != 1:
            raise ValueError("Missing unique beginSensors() in flight source.")
        text = (
            '#include "FlightSensors.h"\nstatic uarc::FlightSensors flightBus(Wire);\n'
            + text
        )
        text = text.replace(
            "void beginSensors() {", "void beginSensors() {\n  " + pair.selection()
        )
    return text
