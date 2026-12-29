"""Offline datasheet values. Each entry describes one channel in one operating mode."""

from math import radians

from app.schemas.analysis import SensorConfig, SensorPreset

_BOSCH = "https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/"
_TDK = "https://invensense.tdk.com/wp-content/uploads/"
_ST = "https://www.st.com/resource/en/datasheet/"
_TE = (
    "https://www.te.com/commerce/DocumentDelivery/DDEController?"
    "Action=srchrtrv&DocFormat=pdf&DocLang=English&DocNm=MS5611-01BA03"
    "&DocType=Data+Sheet&PartCntxt=MS561101BA03-50"
)


def _micro_g(value: float) -> float:
    return round(value * 9.80665e-6, 12)


def _pressure(
    manufacturer: str,
    model: str,
    url: str,
    reference: str,
    conditions: str,
    rms_pa: float,
    rate: int = 25,
) -> SensorPreset:
    return SensorPreset(
        kind="barometer",
        manufacturer=manufacturer,
        model=model,
        url=url,
        reference=reference,
        conditions=conditions,
        settings=SensorConfig(
            preset_id=model.lower(), sampling_rate_hz=rate, noise_rms=rms_pa
        ),
    )


def _imu(
    manufacturer: str,
    model: str,
    url: str,
    reference: str,
    *,
    accel: tuple[int, float, float | tuple[float, float, float], str],
    gyro: tuple[int, float, float, str],
) -> tuple[SensorPreset, SensorPreset]:
    """Convert µg/√Hz and °/s/√Hz to SI. Do not turn offset tolerances into bias."""
    rate, bandwidth, micro_g, accel_note = accel
    gyro_rate, gyro_bandwidth, dps, gyro_note = gyro
    density = (
        tuple(_micro_g(axis) for axis in micro_g)
        if isinstance(micro_g, tuple)
        else _micro_g(micro_g)
    )
    return (
        SensorPreset(
            kind="accelerometer",
            manufacturer=manufacturer,
            model=model,
            url=url,
            reference=reference,
            conditions=accel_note,
            settings=SensorConfig(
                preset_id=model.lower(),
                sampling_rate_hz=rate,
                noise_bandwidth_hz=bandwidth,
                noise_density=density,
            ),
        ),
        SensorPreset(
            kind="gyroscope",
            manufacturer=manufacturer,
            model=model,
            url=url,
            reference=reference,
            conditions=gyro_note,
            settings=SensorConfig(
                preset_id=model.lower(),
                sampling_rate_hz=gyro_rate,
                noise_bandwidth_hz=gyro_bandwidth,
                noise_density=round(radians(dps), 12),
            ),
        ),
    )


# Recording rates are UARC choices. Filter cutoffs approximate white-noise
# bandwidths. See docs/FLIGHT_ANALYSIS.md for locators and modeling assumptions.
PRESETS = (
    _pressure(
        "Bosch Sensortec",
        "BMP280",
        _BOSCH + "bst-bmp280-ds001.pdf",
        "BST-BMP280-DS001 v1.26 · 표 8, 13",
        "표준 해상도 · 압력 ×4 · 온도 ×1 · IIR 끔 · 2.1 Pa RMS",
        2.1,
    ),
    _pressure(
        "Bosch Sensortec",
        "BME280",
        _BOSCH + "bst-bme280-ds002.pdf",
        "BST-BME280-DS001 v1.24 · 표 12",
        "압력 ×4 · 온도 ×1 · IIR 끔 · 25 °C · 2.1 Pa RMS",
        2.1,
    ),
    _pressure(
        "Bosch Sensortec",
        "BMP388",
        _BOSCH + "bst-bmp388-ds001.pdf",
        "BST-BMP388-DS001 v1.7 · 표 6, 8",
        "표준 해상도 · 압력 ×4 · 온도 ×1 · IIR 끔 · 3.2 Pa RMS",
        3.2,
    ),
    _pressure(
        "Bosch Sensortec",
        "BMP390",
        _BOSCH + "bst-bmp390-ds002.pdf",
        "BST-BMP390-DS002 v1.7 · 표 6, 8",
        "표준 해상도 · 압력 ×4 · 온도 ×1 · IIR 끔 · 2.0 Pa RMS",
        2.0,
    ),
    _pressure(
        "Bosch Sensortec",
        "BMP581",
        _BOSCH + "bst-bmp581-ds004.pdf",
        "BST-BMP581-DS004-13 · 표 9",
        "압력 ×16 · 온도 ×1 · 100 kPa · 0.21 Pa RMS · IIR 효과 제외",
        0.21,
        rate=50,
    ),
    _pressure(
        "STMicroelectronics",
        "LPS22HH",
        _ST + "lps22hh.pdf",
        "DocID030890 Rev 2 · 표 20",
        "저잡음 모드 · 저역 통과 필터 ODR/20 · 25 °C · 0.65 Pa RMS",
        0.65,
    ),
    _pressure(
        "TE Connectivity",
        "MS5611-01BA03",
        _TE,
        "MS5611-01BA03 · 2017-06 · p. 4",
        "OSR 4096 · 25 °C · 3 V · RMS 분해능 0.012 mbar를 잡음으로 근사",
        0.012 * 100,
    ),
    *_imu(
        "Bosch Sensortec",
        "BMI088",
        _BOSCH + "bst-bmi088-ds001.pdf",
        "BMI088 v1.9 · 표 4, 5, 8 · p. 39",
        accel=(
            100,
            40,
            (160, 160, 190),
            "일반 모드 · ±3 g · 25 °C · X/Y 160, Z 190 µg/√Hz",
        ),
        gyro=(400, 47, 0.014, "GYRO_BANDWIDTH 0x03 · 47 Hz · 0.014 °/s/√Hz"),
    ),
    *_imu(
        "TDK InvenSense",
        "MPU-6050",
        _TDK + "2015/02/MPU-6000-Datasheet.pdf",
        "PS-MPU-6000A-00 v3.4 · pp. 12–13 · RM v4.2 §4.3",
        accel=(1000, 94, 400, "±2 g · DLPF_CFG 2 · 10 Hz에서 400 µg/√Hz"),
        gyro=(1000, 98, 0.005, "±250 °/s · DLPF_CFG 2 · 10 Hz에서 0.005 °/s/√Hz"),
    ),
    *_imu(
        "TDK InvenSense",
        "MPU-6500",
        "https://invensense.tdk.com/products/motion-tracking/6-axis/mpu-6500/",
        "MPU-6500 제품 페이지 · 잡음 사양",
        accel=(200, 99, 300, "300 µg/√Hz · MPU-9250과 같은 펌웨어 필터 99 Hz로 가정"),
        gyro=(200, 92, 0.01, "0.01 °/s/√Hz · 펌웨어 필터 92 Hz로 가정"),
    ),
    *_imu(
        "TDK InvenSense",
        "MPU-9250",
        _TDK + "2015/02/PS-MPU-9250A-01-v1.1.pdf",
        "PS-MPU-9250A-01 v1.1 · §3.1–3.2",
        accel=(200, 99, 300, "저잡음 모드 · 300 µg/√Hz · 펌웨어 필터 99 Hz로 근사"),
        gyro=(200, 92, 0.01, "0.01 °/s/√Hz · 펌웨어 필터 92 Hz로 근사"),
    ),
    *_imu(
        "TDK InvenSense",
        "ICM-42688-P",
        _TDK + "2020/04/ds-000347_icm-42688-p-datasheet.pdf",
        "DS-000347 v1.8 · 표 1, 2",
        accel=(
            200,
            100,
            (65, 65, 70),
            "10 Hz에서 X/Y 65, Z 70 µg/√Hz · RMS 기준 대역폭 100 Hz",
        ),
        gyro=(200, 100, 0.0028, "10 Hz에서 0.0028 °/s/√Hz · RMS 기준 대역폭 100 Hz"),
    ),
    *_imu(
        "STMicroelectronics",
        "LSM6DSOX",
        _ST + "lsm6dsox.pdf",
        "DS12814 Rev 4 · 표 2",
        accel=(104, 52, 70, "고성능 모드 · ±2 g · 70 µg/√Hz · 대역폭은 ODR/2로 가정"),
        gyro=(104, 52, 0.0038, "고성능 모드 · 3.8 mdps/√Hz · 대역폭은 ODR/2로 가정"),
    ),
    *_imu(
        "STMicroelectronics",
        "LSM6DSO32",
        _ST + "lsm6dso32.pdf",
        "DocID032891 Rev 1 · 표 3",
        accel=(
            104,
            52,
            220,
            "고성능 모드 · ±32 g · 220 µg/√Hz · 대역폭은 ODR/2로 가정",
        ),
        gyro=(104, 52, 0.0038, "고성능 모드 · 3.8 mdps/√Hz · 대역폭은 ODR/2로 가정"),
    ),
)


def sensor_preset(kind: str, preset_id: str) -> SensorPreset:
    for preset in PRESETS:
        if preset.kind == kind and preset.settings.preset_id == preset_id:
            return preset
    raise ValueError(f"Unknown {kind} preset.")
