"""Supported isolated hardware targets for the FLIGHT_SINGLE controller."""

from dataclasses import dataclass

PERIOD_US = 5000
USB_PROTOCOL = 2
DEFAULT_BOARD = "esp32s3"


@dataclass(frozen=True)
class Board:
    label: str
    pio_id: str
    environment: str
    image_suffix: str
    dtr: bool

    def hello(self, source_id: str) -> bytes:
        return (
            f"UARC-BENCH/{USB_PROTOCOL} {self.pio_id} {PERIOD_US} {source_id}\n"
        ).encode("ascii")


BOARDS = {
    "esp32s3": Board(
        "ESP32-S3 DevKitC-1", "esp32-s3-devkitc-1", "uarc-usb-bench", "bin", False
    ),
    "teensy41": Board("Teensy 4.1", "teensy41", "teensy41", "hex", True),
    "teensy40": Board("Teensy 4.0", "teensy40", "teensy40", "hex", True),
    "pico": Board("Raspberry Pi Pico (RP2040)", "pico", "pico", "uf2", True),
}
