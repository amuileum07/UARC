"""Portable parts matched from a schematic. No local paths or firmware."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .common import EngineConfig
from .radio import RadioSettings

Label = Annotated[str, Field(min_length=1, max_length=128)]


class CircuitPart(EngineConfig):
    reference: Label
    model: Label
    role: Literal["barometer", "imu", "radio", "gps", "power", "board", "other"]
    signals: list[Label] = Field(max_length=32)
    # Chosen from the module list. A new schematic keeps these parts.
    added: bool = Field(default=False, exclude_if=lambda v: not v)


class BoardPin(EngineConfig):
    """A board pin whose signal name shows what the flight code uses it for.

    The control pins of a chip on the SPI bus also name that chip.
    """

    signal: Label
    pin: Annotated[int, Field(ge=0, le=99)]
    role: Literal[
        "deploy",
        "arm",
        "launch",
        "battery",
        "cs",
        "ce",
        "irq",
        "irq2",
        "reset",
        "busy",
    ]
    part: Label | None = Field(default=None, exclude_if=lambda v: v is None)


class Circuit(EngineConfig):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    # Only a list of added modules has no source file.
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None
    format: Literal["tel", "kicad_sch", "net", "xml", "csv", "manual"]
    net_count: Annotated[int, Field(ge=0, le=50000)]
    parts: list[CircuitPart] = Field(min_length=1, max_length=128)
    board_pins: list[BoardPin] = Field(
        default_factory=list, max_length=32, exclude_if=lambda v: not v
    )
    radios: list[RadioSettings] = Field(max_length=12)
    notes: list[Annotated[str, Field(max_length=320)]] = Field(max_length=128)

    @model_validator(mode="after")
    def has_source(self):
        if (self.sha256 is None) != (self.format == "manual"):
            raise ValueError("Only an imported schematic has a file hash.")
        return self
