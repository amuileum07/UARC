"""Flight computers of the vehicle and the last PC test of their firmware.

These records stay in the application's data folder. A design file never holds a
firmware path, so opening one can never choose code to run.
"""

import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig, Number

BoardKey = Literal["teensy41", "teensy40", "esp32s3", "esp32", "pico"]
Pin = Annotated[int, Field(ge=0, le=54)]
Level = Literal["high", "low"]
SerialPort = Annotated[int, Field(ge=1, le=8)]
ADC_VOLTS = 3.3
McuId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
RadioModel = Literal[
    "e220",
    "e22",
    "e32",
    "hc12",
    "sik",
    "xbee3",
    "xbee3pro",
    "xbee3zb",
    "xbee3prozb",
    "rylr998",
    "sx1276",
    "sx1262",
    "nrf24",
    "nrf24pa",
]
SerialRate = Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]


@dataclass(frozen=True)
class RadioLimits:
    """What one module lets its user set. None means that it has no such value."""

    channels: tuple[int, int] | None = None
    networks: tuple[int, int] | None = None
    air_rates: tuple[int, ...] = ()
    key: bool = False
    address: bool = False
    fixed: bool = False


EBYTE_RATES = (300, 1200, 2400, 4800, 9600, 19200, 38400, 62500)
XBEE = RadioLimits((11, 26), (0, 0xFFFF), key=True, address=True)
RADIO_LIMITS: dict[str, RadioLimits] = {
    "e220": RadioLimits((0, 80), None, EBYTE_RATES[2:], True, True, True),
    "e22": RadioLimits((0, 80), (0, 255), EBYTE_RATES, True, True, True),
    "e32": RadioLimits((0, 31), None, EBYTE_RATES[:6], False, True, True),
    "hc12": RadioLimits((1, 100)),
    "sik": RadioLimits(
        None,
        (0, 499),
        (4000, 8000, 16000, 19000, 24000, 32000, 48000, 64000, 96000, 128000, 192000, 250000),
    ),
    "xbee3": XBEE,
    "xbee3pro": XBEE,
    # Zigbee firmware. The coordinator chooses the channel and the 16-bit addresses.
    "xbee3zb": RadioLimits(None, (0, 0xFFFF), key=True),
    "xbee3prozb": RadioLimits(None, (0, 0xFFFF), key=True),
    # The channel is the carrier frequency in kHz.
    "rylr998": RadioLimits((820000, 960000), (0, 18), key=True, address=True),
    # Chips on the SPI bus keep nothing. The code writes every value at each start.
    "sx1276": RadioLimits(),
    "sx1262": RadioLimits(),
    "nrf24": RadioLimits(),
    "nrf24pa": RadioLimits(),
}  # fmt: skip
SPI_RADIOS = ("sx1276", "sx1262", "nrf24", "nrf24pa")


class McuRadio(EngineConfig):
    """One radio, as it leaves the user's own setup tool.

    The code may still change these values through the module's commands.
    """

    # None for a chip on the SPI bus.
    serial: SerialPort | None = None
    model: RadioModel = "e220"
    baud: SerialRate = 9600
    m0_pin: Pin | None = None
    m1_pin: Pin | None = None
    aux_pin: Pin | None = None
    cs_pin: Pin | None = None
    irq_pin: Pin | None = None  # DIO0 of an SX1276, DIO1 of an SX1262
    irq2_pin: Pin | None = None  # DIO1 of an SX1276
    reset_pin: Pin | None = None
    busy_pin: Pin | None = None
    ce_pin: Pin | None = None
    # None keeps the value that the module ships with.
    channel: Annotated[int, Field(ge=0, le=960000)] | None = None
    network: Annotated[int, Field(ge=0, le=0xFFFF)] | None = None
    air_rate: Annotated[int, Field(ge=300, le=250000)] | None = None
    address: Annotated[int, Field(ge=0, le=0xFFFF)] = 0
    key: Annotated[int, Field(ge=0, le=0xFFFF)] = 0
    # EBYTE: every packet names its receiver in its first three bytes.
    fixed: bool = False
    # XBee: the module's own SH and SL, then DH and DL. None is derived from the MCU.
    serial_number: Annotated[str, Field(pattern=r"^[0-9A-F]{16}$")] | None = None
    destination: Annotated[str, Field(pattern=r"^[0-9A-F]{16}$")] = "0" * 16
    api: Literal[0, 1, 2] = 0
    output: Literal[0, 2] = 2
    # Zigbee: this module forms the network that the others join.
    coordinator: bool = False

    @property
    def pins(self) -> list[int]:
        # One pin may switch M0 and M1 together.
        pins = [*{self.m0_pin, self.m1_pin}, self.aux_pin, self.cs_pin, self.ce_pin]
        pins += [self.irq_pin, self.irq2_pin, self.reset_pin, self.busy_pin]
        return [pin for pin in pins if pin is not None]

    @model_validator(mode="after")
    def known_to_the_module(self):
        limits = RADIO_LIMITS[self.model]
        if self.model in SPI_RADIOS:
            if self.serial is not None:
                raise ValueError("이 무선 칩은 시리얼 포트가 아니라 SPI로 연결합니다.")
            if self.cs_pin is None:
                raise ValueError("무선 칩의 칩 선택(CS) 핀을 입력하세요.")
            if self.model.startswith("nrf24") and self.ce_pin is None:
                raise ValueError("nRF24L01+의 CE 핀을 입력하세요.")
        elif self.serial is None:
            raise ValueError("무선 모듈을 연결한 시리얼 포트를 고르세요.")
        for value, span, name in (
            (self.channel, limits.channels, "채널"),
            (self.network, limits.networks, "네트워크 ID"),
        ):
            if value is None:
                continue
            if span is None:
                raise ValueError(f"이 무선 모듈에는 {name} 설정이 없습니다.")
            if not span[0] <= value <= span[1]:
                raise ValueError(
                    f"이 무선 모듈의 {name} 범위는 {span[0]}~{span[1]}입니다."
                )
        if self.air_rate is not None and self.air_rate not in limits.air_rates:
            raise ValueError("이 무선 모듈이 지원하지 않는 전파 속도입니다.")
        if (
            (self.key and not limits.key)
            or (self.address and not limits.address)
            or (self.fixed and not limits.fixed)
        ):
            raise ValueError("이 무선 모듈이 지원하지 않는 설정이 있습니다.")
        return self


class McuSettings(EngineConfig):
    """What the user sets for one microcontroller. Pins apply to sketches only."""

    id: McuId
    site: Literal["rocket", "ground"] = "rocket"
    # A ground station is tested together with this rocket MCU.
    partner: McuId | None = None
    name: Annotated[str, Field(min_length=1, max_length=64)]
    board: BoardKey
    reference: Annotated[str, Field(max_length=128)] | None = None
    deploy_pins: list[Pin] = Field(default_factory=list, max_length=8)
    # Pins that open the second, main parachute of a dual deployment.
    main_pins: list[Pin] = Field(default_factory=list, max_length=8)
    main_tolerance_m: Annotated[Number, Field(gt=0, le=1000)] = 50.0
    deploy_level: Level = "high"
    arm_pin: Pin | None = None
    arm_level: Level = "low"
    launch_pin: Pin | None = None
    launch_level: Level = "high"
    # Serial modules of the virtual board. The ports are Serial1 to Serial8.
    gps_serial: SerialPort | None = None
    gps_model: Literal["m10", "m9n", "m8n", "neo6m"] = "m10"
    gps_baud: Annotated[int, Field(ge=4800, le=921600)] = 115200
    radios: list[McuRadio] = Field(default_factory=list, max_length=3)
    # The ESP32's own address. None is derived from the identifier.
    mac: Annotated[str, Field(pattern=r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")] | None = None
    imu_serial: SerialPort | None = None
    imu_baud: Literal[9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600] = (
        115200
    )
    # Commands that the EBIMU already keeps in its own memory, as in "<sor10><soa1>".
    imu_setup: Annotated[str, Field(max_length=200)] = ""
    # Chip selects of sensors on the SPI bus. None leaves them on the I2C bus.
    imu_cs_pin: Pin | None = None
    gyro_cs_pin: Pin | None = None  # The BMI088 has two chips in one case.
    baro_cs_pin: Pin | None = None
    flash_cs_pin: Pin | None = None
    # A phone beside the launch pad that uses the ESP32's web page or Bluetooth.
    phone: Literal["none", "web", "ble", "spp"] = "none"
    phone_path: Annotated[str, Field(pattern=r"^/[!-~]{0,127}$")] = "/"
    phone_text: Annotated[str, Field(max_length=100)] = ""
    fram_address: Annotated[int, Field(ge=0x50, le=0x57)] | None = None
    battery_pins: list[Pin] = Field(default_factory=list, max_length=4)
    battery_v: Annotated[Number, Field(ge=0, le=60)] = 7.4
    battery_divider: Annotated[Number, Field(ge=1, le=100)] = 3.0
    nose_axis: Literal["+x", "-x", "+y", "-y", "+z", "-z"] = "+z"
    earliest_s: Number = -0.5
    latest_s: Number = 2.0

    @property
    def pins(self) -> list[int]:
        pins = [*self.deploy_pins, *self.main_pins, self.arm_pin, self.launch_pin]
        pins += [*self.battery_pins, *(p for r in self.radios for p in r.pins)]
        pins += [self.imu_cs_pin, self.gyro_cs_pin, self.baro_cs_pin, self.flash_cs_pin]
        return [pin for pin in pins if pin is not None]

    @property
    def ports(self) -> list[int]:
        ports = (self.gps_serial, *(r.serial for r in self.radios), self.imu_serial)
        return [port for port in ports if port is not None]

    @property
    def base_mac(self) -> str:
        """The station address. The access point has the next one."""
        tail = self.id[:6].upper()
        return self.mac or f"24:0A:C4:{tail[:2]}:{tail[2:4]}:{tail[4:]}"

    def radio_serial(self, index: int) -> str:
        """The 64-bit address of an XBee. Digi's start with 0013A200."""
        own = self.radios[index].serial_number
        return own or f"0013A200{self.id[index : index + 8].upper()}"

    @model_validator(mode="before")
    @classmethod
    def one_radio_became_a_list(cls, data):
        """Entries of an earlier version had one radio in fields of their own."""
        if not isinstance(data, dict) or not any(k.startswith("lora_") for k in data):
            return data
        old = {k[5:]: v for k, v in data.items() if k.startswith("lora_")}
        data = {k: v for k, v in data.items() if not k.startswith("lora_")}
        if old.get("serial") is not None and not data.get("radios"):
            data["radios"] = [old]
        return data

    @model_validator(mode="after")
    def usable(self):
        if len(self.pins) != len(set(self.pins)):
            raise ValueError("같은 핀을 두 번 지정했습니다.")
        if len(self.ports) != len(set(self.ports)):
            raise ValueError("시리얼 모듈을 서로 다른 포트에 연결하세요.")
        if not re.fullmatch(r"(<\+?[a-z_]+[0-9.]*>)*", self.imu_setup):
            raise ValueError("EBIMU에 저장한 설정은 <sor10><soa1>처럼 입력하세요.")
        volts = self.battery_v / self.battery_divider
        if self.mac and int(self.mac[:2], 16) & 1:
            raise ValueError(
                "MAC 주소의 첫 바이트가 홀수이면 여러 기기를 부르는 주소입니다. 보드의 MAC 주소를 입력하세요."
            )
        if self.battery_pins and volts > ADC_VOLTS:
            raise ValueError(
                f"배터리 측정 핀에 {volts:.2f} V가 걸립니다. 3.3 V를 넘으면 보드가 손상되므로 분압비를 확인하세요."
            )
        if self.phone != "none" and not self.board.startswith("esp32"):
            raise ValueError("이 보드에는 WiFi와 블루투스가 없습니다.")
        if self.phone == "spp" and self.board != "esp32":
            raise ValueError("ESP32-S3에는 BLE만 있고 블루투스 시리얼이 없습니다.")
        if self.earliest_s > self.latest_s:
            raise ValueError("허용 시각의 앞뒤가 바뀌었습니다.")
        if not self.name.strip():
            raise ValueError("MCU 이름을 입력하세요.")
        return self


class FirmwareCase(EngineConfig):
    name: str
    label: str
    passed: bool
    issues: list[str]
    offset_s: Number | None = None
    main_height_m: Number | None = None


class FirmwareResult(EngineConfig):
    state: Literal["passed", "failed", "error"]
    finished_at: str
    code: Literal["flight", "sketch"] | None = None
    source_id: str | None = None
    message: str = ""
    cases: list[FirmwareCase] = Field(default_factory=list)
    serial_text: str = ""
    modules: list[str] = Field(default_factory=list)


class Mcu(EngineConfig):
    settings: McuSettings
    folder: str | None = None
    code: Literal["flight", "sketch"] | None = None
    result: FirmwareResult | None = None


class FirmwareInventory(EngineConfig):
    compiler: str | None
    platform: Literal["windows", "macos", "linux"]
    testing: McuId | None = None
    mcus: list[Mcu]
