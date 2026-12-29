"""A compact downlink packet and the host interfaces of the supported radios."""

import base64
import math
import re
import struct
import zlib
from dataclasses import dataclass

from app.schemas.radio import TRANSPARENT, LoRaSPI, RadioSettings, XBee

NAMES = {
    "lora-sx1262": "LoRa · SX1262 SPI",
    "lora-sx1276": "LoRa · SX1276 SPI",
    "lora-uart": "LoRa · UART",
    "lora-e220": "LoRa · EBYTE E220-900T22S",
    "lora-e22": "LoRa · EBYTE E22-900T22S",
    "lora-e32": "LoRa · EBYTE E32-433T20D",
    "hc12": "HC-12",
    "sik": "SiK Telemetry Radio",
    "lora-rylr998": "LoRa · REYAX RYLR998",
    "xbee3-802154": "XBee 3 PRO · IEEE 802.15.4",
    "xbee3-zigbee": "XBee 3 PRO · Zigbee",
}
BODY = struct.Struct("<4sIi4Bfff")
CRC = struct.Struct("<I")
HEADER = b"UR\x01\x14"
PACKET_SIZE = BODY.size + CRC.size


@dataclass(frozen=True)
class Telemetry:
    seq: int
    time_ms: int
    state: int
    event: int
    reason: int
    sensor_status: int
    pressure_pa: float
    height_m: float
    velocity_m_s: float

    def __post_init__(self):
        if not (
            0 <= self.seq < 2**32
            and 0 <= self.time_ms < 2**31
            and 0 <= self.state <= 11
            and 0 <= self.event <= 255
            and 0 <= self.reason <= 7
            and 0 <= self.sensor_status <= 255
            and all(
                math.isfinite(x) and abs(x) < 3.4e38
                for x in (self.pressure_pa, self.height_m, self.velocity_m_s)
            )
        ):
            raise ValueError("Invalid radio telemetry fields.")

    @classmethod
    def from_row(cls, seq: int, tick_ms: int, row: dict):
        return cls(
            seq,
            tick_ms,
            int(row["state"]),
            int(row["event"]),
            int(row["reason"]),
            int(row["sensor_status"]),
            float(row["pressure_pa"]),
            float(row["height_m"]),
            float(row["velocity_m_s"]),
        )

    def encode(self) -> bytes:
        data = BODY.pack(
            HEADER,
            self.seq,
            self.time_ms,
            self.state,
            self.event,
            self.reason,
            self.sensor_status,
            self.pressure_pa,
            self.height_m,
            self.velocity_m_s,
        )
        return data + CRC.pack(zlib.crc32(data))

    @classmethod
    def decode(cls, packet: bytes):
        if (
            len(packet) != PACKET_SIZE
            or not packet.startswith(HEADER)
            or CRC.unpack_from(packet, BODY.size)[0] != zlib.crc32(packet[: BODY.size])
        ):
            raise ValueError("Bad radio packet length, version or CRC.")
        return cls(*BODY.unpack_from(packet)[1:])


def destination(config: RadioSettings, address: str | None) -> bytes:
    """Use unicast addresses for addressed radios. Never infer a broadcast."""
    if isinstance(config, XBee):
        if (
            address
            and re.fullmatch(r"[0-9a-fA-F]{16}", address)
            and int(address, 16) not in (0xFFFF, 0xFFFFFFFFFFFFFFFF)
        ):
            return bytes.fromhex(address)
        if (
            config.kind == "xbee3-802154"
            and address
            and re.fullmatch(r"[0-9a-fA-F]{4}", address)
            and int(address, 16) < 0xFFFE
        ):
            return bytes.fromhex(address)
        raise ValueError(
            "Specify a unicast XBee --destination in hex (16 digits, or 4 for 802.15.4)."
        )
    if config.kind == "lora-rylr998":
        if (
            address
            and re.fullmatch(r"[0-9]{1,5}", address)
            and 1 <= int(address) <= 65535
        ):
            return str(int(address)).encode()
        raise ValueError("RYLR998 requires a decimal --destination from 1 to 65535.")
    if address is not None:
        raise ValueError("This link does not use a host-side address.")
    return b""


def api_frame(data: bytes, api: int) -> bytes:
    """Digi API checksums exclude length and delimiter. Escape after framing."""
    raw = len(data).to_bytes(2, "big") + data + bytes([0xFF - (sum(data) & 0xFF)])
    if api == 1:
        return b"\x7e" + raw
    wire = bytearray(b"\x7e")
    for byte in raw:
        if byte in (0x7E, 0x7D, 0x11, 0x13):
            wire.append(0x7D)
            byte ^= 0x20
        wire.append(byte)
    return bytes(wire)


def uart_payload(packet: bytes) -> bytes:
    return b"UR1:" + base64.urlsafe_b64encode(packet)


def transmit(config: RadioSettings, sample: Telemetry, dest: bytes) -> bytes:
    packet = sample.encode()
    if isinstance(config, XBee):
        fid = sample.seq % 255 + 1
        if len(dest) == 2 and config.kind == "xbee3-802154":
            data = bytes([0x01, fid]) + dest + b"\x00"
        elif len(dest) == 8:
            data = bytes([0x10, fid]) + dest + b"\xff\xfe\x00\x00"
        else:
            raise ValueError("Missing XBee destination.")
        return api_frame(data + packet, config.api)
    if isinstance(config, LoRaSPI):
        return b"TX " + packet.hex().upper().encode() + b"\n"
    data = uart_payload(packet)
    if config.kind == "lora-rylr998":
        return (
            b"AT+SEND=" + dest + b"," + str(len(data)).encode() + b"," + data + b"\r\n"
        )
    return data + b"\r\n"


@dataclass(frozen=True)
class Received:
    sample: Telemetry
    source: str = ""
    rssi_dbm: float | None = None
    snr_db: float | None = None


@dataclass(frozen=True)
class Status:
    frame_id: int
    code: int


def _api_event(data: bytes, ieee: bool) -> Received | Status | None:
    kind = data[0]
    if kind == 0x8B:
        if len(data) != 7:
            raise ValueError("Malformed XBee transmit status.")
        return Status(data[1], data[5])
    if kind == 0x89 and ieee:
        if len(data) != 3:
            raise ValueError("Malformed XBee legacy status.")
        return Status(data[1], data[2])
    if kind == 0x90:
        address = data[1:9]
        if ieee and address == b"\xff" * 8:
            address = data[9:11]
        return Received(Telemetry.decode(data[12:]), address.hex().upper())
    if ieee and kind in (0x80, 0x81):
        end = 9 if kind == 0x80 else 3
        return Received(
            Telemetry.decode(data[end + 2 :]), data[1:end].hex().upper(), -data[end]
        )
    return None


def _signal(value: bytes) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Invalid signal reading.")
    return number


def _line_event(kind: str, line: bytes) -> Received | Status:
    if kind not in TRANSPARENT:
        if line == b"+OK":
            return Status(0, 0)
        if line.startswith(b"+ERR="):
            code = line[5:]
            return Status(
                0, (int(code) or -1) if code.removeprefix(b"-").isdigit() else -1
            )
    if kind in ("lora-sx1262", "lora-sx1276"):
        prefix, hex_data, rssi, snr = line.split()
        if prefix != b"RX":
            raise ValueError("Unexpected SPI bridge response.")
        return Received(
            Telemetry.decode(bytes.fromhex(hex_data.decode("ascii"))),
            "",
            _signal(rssi),
            _signal(snr),
        )
    source, power, quality = "", None, None
    if kind == "lora-rylr998":
        if not line.startswith(b"+RCV="):
            raise ValueError("Expected a RYLR998 receive indicator.")
        address, length, line, rssi, snr = (
            part.strip() for part in line[5:].split(b",")
        )
        if len(line) != int(length) or not 0 <= int(address) <= 65535:
            raise ValueError("Bad RYLR998 length or address.")
        source, power, quality = str(int(address)), _signal(rssi), _signal(snr)
    if not line.startswith(b"UR1:"):
        raise ValueError("Unexpected UART packet.")
    packet = base64.b64decode(line[4:], altchars=b"-_", validate=True)
    return Received(Telemetry.decode(packet), source, power, quality)


class Decoder:
    """Incremental, bounded serial parser. Preserve packet boundaries across reads."""

    def __init__(self, config: RadioSettings):
        self.config = config
        self.data = bytearray()
        self.errors = 0
        self.escaped = False
        self.active = False
        self.discard = False

    def feed(self, chunk: bytes) -> list[Received | Status]:
        events = []
        for byte in chunk:
            try:
                event = self._byte(byte)
                if event is not None:
                    events.append(event)
            except (ValueError, IndexError):
                self.errors += 1
        return events

    def _byte(self, byte: int):
        if not isinstance(self.config, XBee):
            if byte == 10:
                line = bytes(self.data).rstrip(b"\r")
                self.data.clear()
                self.discard = False
                return _line_event(self.config.kind, line) if line else None
            if not self.discard:
                if len(self.data) >= 256:
                    self.data.clear()
                    self.discard = True
                    raise ValueError("UART line too long.")
                self.data.append(byte)
            return None
        escaped_api = self.config.api == 2
        if byte == 0x7E and (not self.active or escaped_api):
            if self.active:
                self.errors += 1
            self.active, self.escaped = True, False
            self.data.clear()
            return None
        if not self.active:
            return None
        if self.escaped:
            self.escaped = False
            byte ^= 0x20
        elif escaped_api and byte == 0x7D:
            self.escaped = True
            return None
        self.data.append(byte)
        if len(self.data) < 2:
            return None
        length = self.data[0] * 256 + self.data[1]
        if not 1 <= length <= 512:
            self.active = False
            raise ValueError("XBee length out of range.")
        if len(self.data) == length + 3:
            self.active = False
            if sum(self.data[2:]) & 0xFF != 0xFF:
                raise ValueError("XBee API checksum mismatch.")
            return _api_event(
                bytes(self.data[2:-1]), self.config.kind == "xbee3-802154"
            )
        return None
