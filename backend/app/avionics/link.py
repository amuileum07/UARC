"""One request and one matching reply per control tick, over pipes or USB CDC."""

import hashlib
import json
import re
import struct
import subprocess
import sys
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread

from .boards import BOARDS, DEFAULT_BOARD, PERIOD_US, USB_PROTOCOL
from .firmware_sensors import SensorPair
from .toolchain import external_programs, tool_environment

RATE = 1_000_000 // PERIOD_US
REQUEST = struct.Struct("<3I7f")
REPLY = struct.Struct("<10I4f")
OFFLINE_REPLY = struct.Struct("<10I4f10I")
CRC = struct.Struct("<I")
REPLY_SIZE = REPLY.size + CRC.size


@dataclass(frozen=True)
class Response:
    state: int
    event: int
    reason: int
    commands: int
    rejected: int
    sensor_status: int
    baro_samples: int
    step_us: int
    height_m: float
    velocity_m_s: float
    ekf_height_m: float
    ekf_velocity_m_s: float


@dataclass(frozen=True)
class OfflineResponse(Response):
    loop_us: int
    overruns: int
    latch: int
    rejected_code: int
    watchdog_ok: int
    nvs_writes: int
    nvs_errors: int
    nvs_at_boot: int
    pwm_count: int
    ekf_status: int


def request(seq: int, flags: int, sample: tuple[float, ...]) -> bytes:
    if len(sample) != 7 or not all(map(isfinite, sample)):
        raise ValueError("Expected seven finite pressure and inertial values.")
    frame = REQUEST.pack(0x31435255, seq, flags, *sample)
    return frame + CRC.pack(zlib.crc32(frame))


def decode(seq: int, data: bytes, *, offline: bool = False) -> Response:
    layout = OFFLINE_REPLY if offline else REPLY
    if len(data) != layout.size + CRC.size:
        raise RuntimeError(f"Short or missing firmware reply at tick {seq}.")
    if CRC.unpack_from(data, layout.size)[0] != zlib.crc32(data[: layout.size]):
        raise RuntimeError(f"Firmware CRC mismatch at tick {seq}.")
    magic, received, *values = layout.unpack_from(data)
    if magic != 0x31525255 or received != seq:
        raise RuntimeError(f"Unexpected firmware sequence at tick {seq}.")
    if not all(map(isfinite, values)) or values[0] > 11 or values[2] > 7:
        raise RuntimeError(f"Invalid firmware response at tick {seq}.")
    return OfflineResponse(*values) if offline else Response(*values)


@dataclass(frozen=True)
class Bench:
    source_id: str
    exchange: Callable[[bytes], bytes]
    target: str
    offline: bool = False


def _windows_frame_reader(stream, size: int):
    # A dedicated reader thread and a queue cost two scheduler wakeups for
    # each tiny reply. Poll the anonymous pipe directly on paced Windows runs.
    import ctypes
    import msvcrt

    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    ready = ctypes.c_ulong()
    available = ctypes.byref(ready)

    def read():
        start = time.perf_counter_ns()
        while True:
            if not peek(handle, None, 0, None, available, None):
                raise RuntimeError("Native controller pipe closed.")
            if ready.value >= size:
                return stream.read(size)
            elapsed = time.perf_counter_ns() - start
            if elapsed >= 2_000_000_000:
                raise TimeoutError("No response from the native controller.")
            if elapsed > 500_000:
                time.sleep(0.0001)

    return read


@contextmanager
def _native(
    executable: Path,
    hello: bytes,
    *,
    checkpoint: Path | None = None,
    paced: bool = False,
    pair: SensorPair | None = None,
    size: int | None = None,
    settings: dict[str, str] | None = None,
    tail: Callable[[bytes], int] | None = None,
) -> Iterator[Callable[[bytes], bytes]]:
    size = size or (
        OFFLINE_REPLY.size + CRC.size if checkpoint is not None else REPLY_SIZE
    )
    env = tool_environment()
    env.pop("UARC_TEMP_NVS", None)
    env.pop("UARC_IMU", None)
    env.pop("UARC_BARO", None)
    if pair:
        env.update(UARC_IMU=pair.motion, UARC_BARO=pair.pressure)
    if checkpoint is not None:
        env["UARC_TEMP_NVS"] = str(checkpoint.resolve())
    env.update(settings or {})
    direct = paced and sys.platform == "win32"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if direct:
        flags |= subprocess.ABOVE_NORMAL_PRIORITY_CLASS
    with external_programs():
        process = subprocess.Popen(
            [str(executable)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            creationflags=flags,
        )
    reader, writer = process.stdout, process.stdin
    assert reader is not None and writer is not None
    messages: SimpleQueue[bytes] = SimpleQueue()

    def read():
        messages.put(reader.readline(128))
        if direct:
            return
        while data := reader.read(size):
            if tail and len(data) == size and (more := tail(data)):
                data += reader.read(more)
            messages.put(data)
        messages.put(b"")

    def receive():
        try:
            return messages.get(timeout=2)
        except Empty as exc:
            raise TimeoutError("No response from the native controller.") from exc

    def exchange(data: bytes):
        writer.write(data)
        writer.flush()
        return read_frame()

    thread = Thread(target=read, daemon=True)
    thread.start()
    try:
        if receive() != hello:
            raise RuntimeError("The native bench and the source manifest do not match.")
        read_frame = _windows_frame_reader(reader, size) if direct else receive
        yield exchange
    finally:
        with suppress(OSError):
            writer.close()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        thread.join(timeout=1)
        with suppress(OSError):
            reader.close()


@contextmanager
def _usb(
    port: str, hello: bytes, *, dtr: bool = False
) -> Iterator[Callable[[bytes], bytes]]:
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("The USB bench requires pyserial 3.5.") from exc
    # Do not scan or issue flight commands. Wait for a matching unsolicited
    # bench identity before sending even one sample.
    with serial.Serial(
        port=None, baudrate=921600, timeout=0.2, write_timeout=0.2
    ) as device:
        # Teensy and Mbed USB CDC use DTR to signal that the host is ready.
        device.dtr = dtr
        device.rts = False
        device.port = port
        device.open()
        device.reset_input_buffer()
        until = time.monotonic() + 4
        while time.monotonic() < until:
            line = device.read_until(b"\n", size=128)
            if line == hello:
                break
            if line.startswith(b"UARC-BENCH/") and line.endswith(b"\n"):
                raise RuntimeError(
                    "USB bench board, protocol or source mismatch. No samples sent."
                )
        else:
            raise RuntimeError("No matching UARC bench identity. No samples sent.")

        first = True

        def exchange(data: bytes) -> bytes:
            nonlocal first
            # Simulation setup may span several 200 ms identity broadcasts.
            # Discard queued copies and allow one that races the first write.
            if first:
                device.reset_input_buffer()
            if device.write(data) != len(data):
                raise RuntimeError("Incomplete USB write.")
            reply = device.read(REPLY_SIZE)
            if first:
                if len(hello) >= REPLY_SIZE and reply == hello[:REPLY_SIZE]:
                    if reply + device.read(len(hello) - REPLY_SIZE) != hello:
                        raise RuntimeError("USB bench identity changed.")
                    reply = device.read(REPLY_SIZE)
                elif b"\n" in reply:
                    cut = reply.index(b"\n") + 1
                    if hello.endswith(reply[:cut]):
                        reply = reply[cut:] + device.read(cut)
            first = False
            return reply

        yield exchange


@contextmanager
def connect(
    folder: Path, port: str | None = None, *, board: str | None = None
) -> Iterator[Bench]:
    if board is not None and (board not in BOARDS or not port):
        raise ValueError("Select a supported USB board and specify its port.")
    folder = folder.resolve()
    manifest = json.loads((folder / "bench.json").read_text(encoding="utf-8"))
    if isinstance(manifest, dict) and "offline_protocol" in manifest:
        raise ValueError("Offline builds require the PC-only verification suite.")
    source_id = manifest.get("source_id") if isinstance(manifest, dict) else None
    if (
        not isinstance(source_id, str)
        or not re.fullmatch("[0-9a-f]{64}", source_id)
        or manifest.get("period_us") != PERIOD_US
    ):
        raise ValueError("Invalid UARC bench manifest.")
    legacy = f"UARC-BENCH/1 {PERIOD_US} {source_id}\n".encode("ascii")
    if not port:
        exe = folder / ("uarc-bench.exe" if sys.platform == "win32" else "uarc-bench")
        with _native(exe, legacy) as exchange:
            yield Bench(source_id, exchange, "native")
        return

    key = board or DEFAULT_BOARD
    profile = BOARDS[key]
    version = manifest.get("usb_protocol", 1)
    if version == USB_PROTOCOL:
        hello = profile.hello(source_id)
    elif version == 1 and key == DEFAULT_BOARD:
        # Old manifests and their ESP32-S3 image predate board identifiers.
        hello = legacy
    else:
        raise ValueError("Incompatible USB manifest. Rebuild the bench for this board.")
    with _usb(port, hello, dtr=profile.dtr) as exchange:
        yield Bench(source_id, exchange, f"{key}-usb")


@contextmanager
def connect_offline(
    folder: Path,
    checkpoint: Path,
    *,
    paced: bool = False,
    pair: SensorPair | None = None,
) -> Iterator[Bench]:
    """Trust only an explicit local build. A temporary checkpoint can span boots."""
    folder = folder.resolve()
    manifest = json.loads((folder / "bench.json").read_text(encoding="utf-8"))
    exe = folder / ("uarc-bench.exe" if sys.platform == "win32" else "uarc-bench")
    if (
        not isinstance(manifest, dict)
        or manifest.get("offline_protocol") != 1
        or manifest.get("period_us") != PERIOD_US
        or manifest.get("physical_outputs") is not False
        or manifest.get("variant") not in ("original", "candidate")
        or not re.fullmatch("[0-9a-f]{64}", str(manifest.get("source_id", "")))
        or manifest.get("native_sha256") != hashlib.sha256(exe.read_bytes()).hexdigest()
    ):
        raise ValueError("Offline executable or manifest mismatch. Rebuild the bench.")
    source_id = manifest["source_id"]
    hello = f"UARC-OFFLINE/1 {PERIOD_US} {source_id}\n".encode("ascii")
    if pair and not manifest.get("virtual_drivers", {}).get("sensor_selection"):
        raise ValueError(
            "Rebuild with --offline --virtual-drivers to select flight sensors."
        )
    with _native(exe, hello, checkpoint=checkpoint, paced=paced, pair=pair) as exchange:
        yield Bench(source_id, exchange, "native", offline=True)
