"""Portable parts matched from a schematic. No local paths or firmware."""

from typing import Annotated, Literal

from pydantic import Field

from .common import EngineConfig
from .radio import RadioSettings

Label = Annotated[str, Field(min_length=1, max_length=128)]


class CircuitPart(EngineConfig):
    reference: Label
    model: Label
    role: Literal["barometer", "imu", "radio", "board", "other"]
    signals: list[Label] = Field(max_length=32)


class BoardPin(EngineConfig):
    """A board pin whose signal name shows what the flight code uses it for."""

    signal: Label
    pin: Annotated[int, Field(ge=0, le=99)]
    role: Literal["deploy", "arm", "launch"]


class Circuit(EngineConfig):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    format: Literal["tel", "kicad_sch", "net", "xml", "csv"]
    net_count: Annotated[int, Field(ge=0, le=50000)]
    parts: list[CircuitPart] = Field(min_length=1, max_length=128)
    board_pins: list[BoardPin] = Field(
        default_factory=list, max_length=32, exclude_if=lambda v: not v
    )
    radios: list[RadioSettings] = Field(max_length=6)
    notes: list[Annotated[str, Field(max_length=320)]] = Field(max_length=128)
