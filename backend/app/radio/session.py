"""Rate-limited telemetry from a control trace or a running bench."""

import math
import random
import time
from collections.abc import Callable, Iterable
from queue import SimpleQueue
from threading import BoundedSemaphore, Thread

from app.avionics.boards import PERIOD_US
from app.schemas.radio import LoRaSPI, RadioSettings, SerialRadio, XBee

from .codec import (
    PACKET_SIZE,
    Decoder,
    Received,
    Status,
    Telemetry,
    api_frame,
    destination,
    transmit,
)
from .transport import read_events, send_one

MAX_RECORDS = 250_000


def airtime_ms(config: LoRaSPI) -> float:
    """Explicit header, CRC on, 8-symbol preamble, SF7..12, automatic LDRO."""
    sf = config.spreading_factor
    symbol_ms = 2**sf / config.bandwidth_khz
    denominator = 4 * (sf - 2 * int(symbol_ms >= 16))
    blocks = math.ceil((8 * PACKET_SIZE - 4 * sf + 28 + 16) / denominator)
    return (8 + 4.25 + 8 + max(blocks, 0) * config.coding_rate) * symbol_ms


def _virtual_rx(config: RadioSettings, outgoing: bytes) -> bytes:
    """Pull payload bytes off the actual TX frame and wrap them in an RX indicator."""
    if isinstance(config, XBee):
        raw = bytearray()
        escaped = False
        for byte in outgoing[1:]:
            if escaped:
                byte ^= 0x20
                escaped = False
            elif config.api == 2 and byte == 0x7D:
                escaped = True
                continue
            raw.append(byte)
        if (
            outgoing[:1] != b"\x7e"
            or escaped
            or int.from_bytes(raw[:2], "big") != len(raw) - 3
            or sum(raw[2:]) & 0xFF != 0xFF
            or raw[2] != 0x10
        ):
            raise ValueError("Invalid XBee TX request.")
        data = raw[16:-1]
        return api_frame(
            b"\x90" + bytes.fromhex("0013A20000000001FFFE00") + data, config.api
        )
    if isinstance(config, LoRaSPI):
        if not outgoing.startswith(b"TX "):
            raise ValueError("Invalid bridge TX request.")
        return b"RX " + outgoing[3:].strip() + b" 0 0\n"
    if config.kind == "lora-rylr998":
        address, length, line = outgoing.strip().split(b",")
        if not address.startswith(b"AT+SEND=") or len(line) != int(length):
            raise ValueError("Invalid RYLR998 TX request.")
        return b"+RCV=1," + str(len(line)).encode() + b"," + line + b",0,0\r\n"
    return outgoing


def samples(config: RadioSettings, rows: Iterable[dict]) -> list[Telemetry]:
    """Validate the complete trace before a replay can open a serial port."""
    result = []
    expected = 0
    for index, row in enumerate(rows):
        if index >= 900_000:
            raise ValueError("Control trace exceeds the virtual clock capacity.")
        ms = float(row["time_s"]) * 1000
        if not math.isfinite(ms):
            raise ValueError("Invalid time in control trace.")
        if ms < 0 and not expected:
            continue
        if abs(ms - expected) > 1e-5:
            raise ValueError(
                "Expected continuous 5 ms control ticks starting at launch."
            )
        if not expected % config.period_ms:
            result.append(Telemetry.from_row(len(result), expected, row))
        expected += PERIOD_US // 1000
    if not result:
        raise ValueError("No post-launch telemetry in the control trace.")
    return result


class Session:
    def __init__(self, config: RadioSettings, mode: str):
        self.config = config
        self.mode = mode
        self.rows = []
        self.invalid = 0
        self.gaps = 0
        self.repeated_or_old = 0
        self.error = None

    def record(
        self,
        sample: Telemetry,
        status: str,
        size: int = 0,
        duration_ms: float | None = None,
    ):
        if len(self.rows) >= MAX_RECORDS:
            raise ValueError("Radio trace is full.")
        entry = {
            **vars(sample),
            "status": status,
            "uart_tx_bytes": size,
            "duration_ms": duration_ms,
            "source": "",
            "rssi_dbm": None,
            "snr_db": None,
        }
        self.rows.append(entry)
        return entry


def simulate(config: RadioSettings, trace: list[Telemetry]) -> Session:
    """Single-channel model with no backlog. A busy transmitter skips the current tick."""
    run = Session(config, "simulate")
    simulated_address = (
        "0013A20000000002"
        if isinstance(config, XBee)
        else "2"
        if config.kind == "lora-rylr998"
        else None
    )
    dest = destination(config, simulated_address)
    channel = config.link_ms
    if isinstance(config, LoRaSPI):
        channel += airtime_ms(config)
    if isinstance(config, SerialRadio):
        # The rated speed leaves out the preamble and header, so this is a minimum.
        channel += 8000 * len(transmit(config, trace[0], dest)) / config.air_rate_bps
    rng, decoder, available = random.Random(config.seed), Decoder(config), 0.0
    for sample in trace:
        if sample.time_ms < available:
            run.record(sample, "busy")
            continue
        outgoing = transmit(config, sample, dest)
        incoming = _virtual_rx(config, outgoing)
        # 8N1 serialization at each end, with no overlap, is a model assumption.
        duration = 10000 * (len(outgoing) + len(incoming)) / config.baud + channel
        available = sample.time_ms + duration
        if rng.random() < config.loss_probability:
            status = "lost"
        else:
            received = decoder.feed(incoming)
            if (
                len(received) != 1
                or not isinstance(received[0], Received)
                or received[0].sample.encode() != sample.encode()
            ):
                raise RuntimeError("Radio receive format failed its round trip.")
            status = "simulated_rx"
        run.record(sample, status, len(outgoing), duration)
    return run


class Sender(Session):
    """Only the worker touches the radio. Never queue stale control samples."""

    def __init__(self, config: RadioSettings, device, dest: bytes):
        super().__init__(config, "send")
        self.device = device
        self.dest = dest
        self._free = BoundedSemaphore(1)
        self._mailbox = SimpleQueue()
        self._thread = Thread(target=self._work, daemon=True, name="telemetry-radio")

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._mailbox.put(None)
        self._thread.join()

    def offer(self, row: dict):
        # Called after the controller response has been consumed. Zero serial I/O here.
        ms = round(row["time_s"] * 1000)
        if ms >= 0 and not ms % self.config.period_ms:
            try:
                self.submit(Telemetry.from_row(len(self.rows), ms, row))
            except ValueError as exc:
                self.error = str(exc)

    def submit(self, sample: Telemetry):
        if self.error:
            self.record(sample, "offline")
        elif self._free.acquire(blocking=False):
            try:
                entry = self.record(sample, "pending")
            except Exception:
                self._free.release()
                raise
            self._mailbox.put((sample, entry))
        else:
            self.record(sample, "busy")

    def _work(self):
        decoder = Decoder(self.config)
        while (item := self._mailbox.get()) is not None:
            sample, entry = item
            start = time.monotonic()
            try:
                data = transmit(self.config, sample, self.dest)
                fid = sample.seq % 255 + 1 if isinstance(self.config, XBee) else 0
                entry["status"] = send_one(self.device, decoder, data, fid)
                entry["uart_tx_bytes"] = len(data)
            except (OSError, ValueError, RuntimeError) as exc:
                entry["status"] = "failed"
                self.error = str(exc)
            finally:
                entry["duration_ms"] = (time.monotonic() - start) * 1000
                self.invalid = decoder.errors
                self._free.release()

    def replay(self, trace: list[Telemetry]):
        start = time.monotonic()
        for sample in trace:
            due = start + sample.time_ms / 1000
            time.sleep(max(0, due - time.monotonic()))
            if self.error:
                break
            self.submit(sample)


def receive(
    config: RadioSettings,
    device,
    seconds: float,
    *,
    on_packet: Callable[[dict], None] | None = None,
) -> Session:
    run = Session(config, "receive")
    decoder = Decoder(config)
    latest = {}
    started = time.monotonic()
    try:
        for event in read_events(device, decoder, started + seconds):
            if isinstance(event, Status):
                if event.code:
                    run.error = f"Radio error {event.code}"
                    break
                continue
            entry = run.record(event.sample, "received")
            entry.update(
                source=event.source,
                rssi_dbm=event.rssi_dbm,
                snr_db=event.snr_db,
                rx_elapsed_ms=(time.monotonic() - started) * 1000,
            )
            if on_packet:
                on_packet(entry)
            seq = event.sample.seq
            last = latest.get(event.source)
            if last is not None and seq <= last:
                run.repeated_or_old += 1
            else:
                if last is not None:
                    run.gaps += seq - last - 1
                latest[event.source] = seq
            if len(run.rows) == MAX_RECORDS:
                run.error = "Radio trace reached its record limit."
                break
    except OSError as exc:
        run.error = str(exc)
    run.invalid = decoder.errors
    return run
