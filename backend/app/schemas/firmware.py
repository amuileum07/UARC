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
    nose_axis: Literal["+x", "-x", "+y", "-y", "+z", "-z"] = "+z"
    earliest_s: Number = -0.5
    latest_s: Number = 2.0

    @model_validator(mode="after")
    def usable(self):
        pins = [*self.deploy_pins, self.arm_pin, self.launch_pin]
        used = [pin for pin in pins if pin is not None]
        if len(used) != len(set(used)):
            raise ValueError("같은 핀을 두 번 지정했습니다.")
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
