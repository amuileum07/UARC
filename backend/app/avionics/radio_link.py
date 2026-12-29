"""Radio frames between two simulated boards, and whether they reach each other.

Each board's own radio compares addresses, channels and keys. This side only
knows the distance. No packet leaves the PC.
"""

import struct
from dataclasses import dataclass, field, replace
from math import cos, hypot, log10, radians

from app.schemas import GroundStation
from app.terrain import EARTH_RADIUS_M

HEADER = struct.Struct("<BbBB4H4Ii2Q")
STATS = (
    "baud",
    "bytes",
    "packets",
    "lost",
    "garbled",
    "asleep",
    "heard",
    "heard_bytes",
    "unread",
    "family",
    "channel",
    "rate",
    "network",
    "key",
    "address",
    "busy",
    "deaf",
    "acked",
    "failed",
    "wrong_speed",
    "taken",
    "format",
)
STATS_FORMAT = struct.Struct(f"<{len(STATS)}I")
# Reasons that a radio refuses a frame, most basic first.
REFUSALS = (
    "family",
    "channel",
    "rate",
    "network",
    "key",
    "address",
    "format",
    "deaf",
    "busy",
)
E220, E22, E32, HC12, SIK, XBEE, WIFI, RYLR998, LORA, NRF24, ZIGBEE, BLE = range(1, 13)
ACK, BEACON, JOIN, NOTICE = 2, 4, 16, 32
HC12_LIMITS = {500: -124, 5000: -116, 15000: -111, 58000: -106}
NRF24_LIMITS = {250000: -94, 1000000: -85, 2000000: -82}
ROCKET_ANTENNA_M = 1.0  # Height of the rocket's antenna while it stands on the ground.


@dataclass(frozen=True)
class Frame:
    family: int
    power: int
    flags: int
    id: int
    size: int
    network: int
    key: int
    from16: int
    channel: int
    rate: int
    start_us: int
    end_us: int
    rssi: int
    source: int
    target: int
    data: bytes = b""

    @property
    def carries_data(self) -> bool:
        return not self.flags & (ACK | BEACON | JOIN | NOTICE)

    @property
    def megahertz(self) -> float:
        return {
            E220: 850.125 + self.channel,
            E22: 850.125 + self.channel,
            E32: 410.0 + self.channel,
            HC12: 433.4 + 0.4 * (self.channel - 1),
            SIK: 915.0,
            RYLR998: self.channel / 1000,
            LORA: self.channel / 1e6,
            NRF24: 2400.0 + self.channel,
        }.get(self.family, 2440.0)

    @property
    def sensitivity(self) -> float:
        """Weakest signal in dBm that the receiver still decodes.

        Data sheet or manual values where one is public, else scaled with the
        air rate. See docs/MCU_FIRMWARE_KO.md for the sources and the guesses.
        """
        if self.family in (E220, E22, E32):
            return -129 + 10 * log10(self.rate / 2400)
        if self.family == HC12:
            return HC12_LIMITS.get(self.rate, -100)
        if self.family == SIK:
            return -121 + 10 * log10(self.rate / 4000)
        if self.family in (RYLR998, LORA):
            unit = 1000 if self.family == RYLR998 else 1000000
            spread, width = divmod(self.rate, unit)
            width *= 1000000 // unit
            return -174 + 10 * log10(width) + 6 + 10 - 2.5 * spread
        if self.family == NRF24:
            return NRF24_LIMITS.get(self.rate, -82)
        if self.family == BLE:
            return -94
        if self.family == WIFI:
            return -98 if self.rate >= 1000000 else -105
        return -103


def pack(frames: list[Frame]) -> bytes:
    return b"".join(
        HEADER.pack(*(getattr(f, name) for name in FIELDS)) + f.data for f in frames
    )


FIELDS = tuple(Frame.__dataclass_fields__)[:-1]


def unpack(data: bytes) -> list[Frame]:
    frames, at = [], 0
    while at < len(data):
        head = HEADER.unpack_from(data, at)
        at += HEADER.size
        frames.append(Frame(*head, data=data[at : at + head[4]]))
        at += head[4]
    return frames


def ground_offset(station: GroundStation, environment) -> tuple[float, float, float]:
    """East, north and height of the ground station's soil from the launch point, m."""
    north = radians(station.latitude - environment.latitude) * EARTH_RADIUS_M
    east = (
        radians((station.longitude - environment.longitude + 180) % 360 - 180)
        * EARTH_RADIUS_M
        * cos(radians(environment.latitude))
    )
    height = station.elevation_m
    return east, north, 0.0 if height is None else height - environment.elevation


@dataclass
class Direction:
    """What one side sent to the other between the launch and the landing."""

    sent: int = 0
    reached: int = 0
    farthest_m: float = 0.0
    weakest_dbm: float | None = None
    margin_db: float | None = None
    last_s: float = 0.0
    longest_gap_s: float = 0.0
    track: list[tuple[float, float, float, float]] = field(default_factory=list)


class Air:
    """Carries frames with a free-space loss, or a plane-earth loss near the ground."""

    def __init__(self, station: GroundStation, environment):
        self.station = station
        self.east, self.north, self.up = ground_offset(station, environment)
        self.elevation = environment.elevation
        self.down, self.back = Direction(), Direction()
        self.waiting: list[tuple[bool, Frame]] = []

    def distance(self, motion) -> float:
        return hypot(
            motion[0] - self.east,
            motion[1] - self.north,
            motion[2]
            - self.elevation
            + ROCKET_ANTENNA_M
            - self.up
            - self.station.antenna_height_m,
        )

    def level(self, frame: Frame, motion) -> float:
        distance = max(self.distance(motion), 1.0)
        free = 20 * log10(distance) + 20 * log10(frame.megahertz) - 27.55
        rocket = max(motion[2] - self.elevation, 0.0) + ROCKET_ANTENNA_M
        flat = 40 * log10(distance) - 20 * log10(rocket * self.station.antenna_height_m)
        return (
            frame.power
            + self.station.antenna_gain_dbi
            - self.station.loss_db
            - max(free, flat)
        )

    def send(self, frames: list[Frame], to_ground: bool) -> None:
        self.waiting += [(to_ground, frame) for frame in frames]

    def deliver(self, now_us: int, time_s: float, motion):
        """Frames whose last bit is out by now, as lists for the rocket and the ground."""
        rocket, ground, later = [], [], []
        for to_ground, frame in self.waiting:
            if 0 < (frame.end_us - now_us) % 2**32 < 2**31:  # Still on air
                later.append((to_ground, frame))
                continue
            level = self.level(frame, motion)
            margin = level - frame.sensitivity
            if frame.carries_data and time_s >= 0:
                self._note(
                    self.down if to_ground else self.back, time_s, motion, level, margin
                )
            if margin >= 0:
                target = ground if to_ground else rocket
                target.append(replace(frame, rssi=round(level)))
        self.waiting = later
        return rocket, ground

    def _note(self, side, time_s, motion, level, margin):
        distance = self.distance(motion)
        side.sent += 1
        if margin >= 0:
            side.reached += 1
            side.farthest_m = max(side.farthest_m, distance)
            if side.weakest_dbm is None or level < side.weakest_dbm:
                side.weakest_dbm = level
            if side.margin_db is None or margin < side.margin_db:
                side.margin_db = margin
            side.longest_gap_s = max(side.longest_gap_s, time_s - side.last_s)
            side.last_s = time_s
        side.track.append((time_s, distance, level, margin))
