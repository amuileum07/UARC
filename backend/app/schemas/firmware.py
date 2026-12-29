"""Flight computers of the vehicle and the last PC test of their firmware.

These records stay in the application's data folder. A design file never holds a
firmware path, so opening one can never choose code to run.
"""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig, Number

BoardKey = Literal["teensy41", "teensy40", "esp32s3", "esp32", "pico"]
Pin = Annotated[int, Field(ge=0, le=54)]
Level = Literal["high", "low"]
SerialPort = Annotated[int, Field(ge=1, le=8)]
McuId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class McuSettings(EngineConfig):
    """What the user sets for one microcontroller. Pins apply to sketches only."""

    id: McuId
    name: Annotated[str, Field(min_length=1, max_length=64)]
    board: BoardKey
    reference: Annotated[str, Field(max_length=128)] | None = None
    deploy_pins: list[Pin] = Field(default_factory=list, max_length=8)
    deploy_level: Level = "high"
    arm_pin: Pin | None = None
    arm_level: Level = "low"
    launch_pin: Pin | None = None
    launch_level: Level = "high"
    # Serial modules of the virtual board. The ports are Serial1 to Serial8.
    gps_serial: SerialPort | None = None
    gps_model: Literal["m10", "m9n", "m8n", "neo6m"] = "m10"
    gps_baud: Annotated[int, Field(ge=4800, le=921600)] = 115200
    lora_serial: SerialPort | None = None
    lora_model: Literal["e220", "e22", "e32", "hc12", "sik"] = "e220"
    lora_baud: Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] = 9600
    lora_m0_pin: Pin | None = None
    lora_m1_pin: Pin | None = None
    lora_aux_pin: Pin | None = None
    nose_axis: Literal["+x", "-x", "+y", "-y", "+z", "-z"] = "+z"
    earliest_s: Number = -0.5
    latest_s: Number = 2.0

    @property
    def pins(self) -> list[int]:
        # One pin may switch the radio's M0 and M1 together.
        modes = {self.lora_m0_pin, self.lora_m1_pin}
        pins = [*self.deploy_pins, self.arm_pin, self.launch_pin, self.lora_aux_pin]
        return [pin for pin in (*pins, *modes) if pin is not None]

    @model_validator(mode="after")
    def usable(self):
        if len(self.pins) != len(set(self.pins)):
            raise ValueError("같은 핀을 두 번 지정했습니다.")
        if self.gps_serial is not None and self.gps_serial == self.lora_serial:
            raise ValueError("GPS와 무선 모듈을 서로 다른 시리얼 포트에 연결하세요.")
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
