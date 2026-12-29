"""Explicit serial connections with bounded reads and one outstanding frame."""

import math
import time
from collections.abc import Iterator
from contextlib import contextmanager

from app.schemas.radio import TRANSPARENT, LoRaSPI, RadioSettings

from .codec import Decoder, Received, Status


def _write(device, data: bytes):
    if device.write(data) != len(data):
        raise OSError("Short write to the telemetry port.")


def _read_line(device, deadline: float, limit: int = 96) -> bytes | None:
    buffer = bytearray()
    while time.monotonic() < deadline:
        chunk = device.read_until(b"\n", size=limit - len(buffer))
        if not chunk:
            continue
        buffer.extend(chunk)
        if buffer.endswith(b"\n"):
            return bytes(buffer).strip()
        if len(buffer) >= limit:
            buffer.clear()
    return None


def _setup_bridge(device, config: LoRaSPI, frequency_mhz: float, receive: bool):
    chip = config.kind.split("-")[1].upper()
    hello = f"UARC-LORA/1 {chip}".encode()
    end = time.monotonic() + 4
    while (line := _read_line(device, end)) is not None:
        if line == hello:
            break
        if line.startswith(b"UARC-"):
            raise RuntimeError("Wrong radio bridge identity. No configuration sent.")
    else:
        raise TimeoutError(
            "Missing matching LoRa bridge identity. No configuration sent."
        )
    role = "RX" if receive else "TX"
    _write(
        device,
        (
            f"OPEN {role} {frequency_mhz:.6f} {config.bandwidth_khz} "
            f"{config.spreading_factor} {config.coding_rate} {config.power_dbm} "
            f"{config.tcxo_v:.1f}\n"
        ).encode(),
    )
    end = time.monotonic() + 5
    while (line := _read_line(device, end)) is not None:
        if line == b"+READY":
            return
        if line.startswith(b"+ERR="):
            raise RuntimeError(f"LoRa bridge rejected setup ({line!r}).")
    raise TimeoutError("LoRa bridge did not confirm setup.")


@contextmanager
def open_radio(
    config: RadioSettings, port: str, frequency_mhz: float | None, *, receive: bool
):
    import serial

    if not port.strip():
        raise ValueError("Specify a radio serial port.")
    if isinstance(config, LoRaSPI):
        if (
            not frequency_mhz
            or not math.isfinite(frequency_mhz)
            or not 0 < frequency_mhz <= 1000
        ):
            raise ValueError(
                "Specify an authorized --frequency-mhz for the SPI bridge."
            )
    elif frequency_mhz is not None:
        raise ValueError("Frequency is only configured for the UARC SPI bridge.")
    with serial.Serial(
        port=None, baudrate=config.baud, timeout=0.05, write_timeout=0.5
    ) as device:
        device.dtr = False
        device.rts = False
        device.port = port
        device.open()
        device.reset_input_buffer()
        if isinstance(config, LoRaSPI):
            _setup_bridge(device, config, frequency_mhz, receive)
        yield device


def read_events(device, decoder: Decoder, end: float) -> Iterator[Received | Status]:
    while time.monotonic() < end:
        chunk = device.read(min(1024, device.in_waiting or 1))
        if chunk:
            yield from decoder.feed(chunk)


def send_one(device, decoder: Decoder, data: bytes, frame_id: int) -> str:
    _write(device, data)
    if decoder.config.kind in TRANSPARENT:
        return "written"
    # A local radio status is not proof of reception by the ground application.
    for event in read_events(device, decoder, time.monotonic() + 5):
        if isinstance(event, Status) and event.frame_id == frame_id:
            return f"error_{event.code}" if event.code else "radio_ok"
    # Stop after a timeout. An unnumbered late +OK cannot acknowledge another packet.
    raise TimeoutError("Radio response timeout.")
