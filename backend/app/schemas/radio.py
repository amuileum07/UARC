"""Portable telemetry settings. Device paths and RF destinations stay on the CLI."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from .common import EngineConfig, Number


class RadioBase(EngineConfig):
    period_ms: int = Field(default=200, ge=20, le=60000, multiple_of=5)
    baud: int = Field(default=115200, ge=1200, le=3000000)
    # Synthetic parameters only. No drops are injected on serial connections.
    loss_probability: Number = Field(default=0, ge=0, le=1)
    seed: int = Field(default=42, ge=0, lt=2**32)
    link_ms: Number = Field(default=0, ge=0, le=60000)


class LoRaSPI(RadioBase):
    kind: Literal["lora-sx1262", "lora-sx1276"]
    bandwidth_khz: Literal[125, 250, 500] = 125
    spreading_factor: int = Field(default=7, ge=7, le=12)
    coding_rate: int = Field(default=5, ge=5, le=8)
    power_dbm: int = Field(default=2, ge=2, le=17)
    tcxo_v: Literal[0.0, 1.6, 1.7, 1.8, 2.2, 2.4, 2.7, 3.0, 3.3] = 0.0

    @model_validator(mode="after")
    def check_tcxo(self):
        if self.kind != "lora-sx1262" and self.tcxo_v:
            raise ValueError("Only the SX1262 bridge supports a DIO3 TCXO voltage.")
        return self


class LoRaUART(RadioBase):
    kind: Literal["lora-uart", "lora-rylr998"]
    link_ms: Number = Field(default=150, ge=0, le=60000)


class SerialRadio(RadioBase):
    """A transparent modem with a rated air speed, at its factory settings."""

    baud: Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] = 9600
    air_rate_bps: int
    link_ms: Number = Field(default=50, ge=0, le=60000)


class LoRaE220(SerialRadio):
    """EBYTE E220-900T22S/D."""

    kind: Literal["lora-e220"]
    air_rate_bps: Literal[2400, 4800, 9600, 19200, 38400, 62500] = 2400


class LoRaE22(SerialRadio):
    """EBYTE E22-900T22S."""

    kind: Literal["lora-e22"]
    air_rate_bps: Literal[300, 1200, 2400, 4800, 9600, 19200, 38400, 62500] = 2400


class LoRaE32(SerialRadio):
    """EBYTE E32-433T20D."""

    kind: Literal["lora-e32"]
    air_rate_bps: Literal[300, 1200, 2400, 4800, 9600, 19200] = 2400


class HC12(SerialRadio):
    """HC-12 in its default FU3 mode, where the serial speed sets the air speed."""

    kind: Literal["hc12"]
    air_rate_bps: Literal[5000, 15000, 58000, 236000] = 15000


class SiK(SerialRadio):
    """SiK telemetry radio such as the Holybro V3."""

    kind: Literal["sik"]
    baud: Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] = 57600
    air_rate_bps: Literal[
        4000, 8000, 16000, 19000, 24000, 32000, 48000, 64000, 96000, 128000, 192000,
        250000,
    ] = 64000  # fmt: skip


class XBee(RadioBase):
    kind: Literal["xbee3-802154", "xbee3-zigbee"]
    api: Literal[1, 2] = 1
    link_ms: Number = Field(default=10, ge=0, le=60000)


RadioSettings = Annotated[
    LoRaSPI | LoRaUART | LoRaE220 | LoRaE22 | LoRaE32 | HC12 | SiK | XBee,
    Field(discriminator="kind"),
]
# These modems pass bytes through and never answer the host.
TRANSPARENT = ("lora-uart", "lora-e220", "lora-e22", "lora-e32", "hc12", "sik")
RADIO_SETTINGS = TypeAdapter(RadioSettings)
