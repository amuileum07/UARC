"""Build one Arduino sketch for the PC and fly it in the simulator.

The sketch compiles against virtual pins, buses and sensors. Nothing here opens
a serial port, uploads an image or changes the user's source folder.
"""

import configparser
import hashlib
import os
import re
import shlex
import shutil
import struct
import sys
import zlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import cos, degrees, hypot, radians
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.config import bundled_file
from app.schemas import SensorSuite
from app.schemas.firmware import McuSettings
from app.simulation.engine import build_simulation, summarize_flight
from app.terrain import EARTH_RADIUS_M

from .assessment import fault_transform
from .bench_build import CompileError
from .firmware_sensors import SensorPair
from .flight import WARMUP as FAULT_ORIGIN
from .flight import ControlLoop, ground_samples, verify_flight
from .libraries import LibraryStore
from .library_archive import unpack
from .link import CRC, PERIOD_US, RATE, Bench, _native
from .radio_link import REFUSALS, STATS, STATS_FORMAT, Air, Frame, pack
from .radio_link import unpack as unpack_frames
from .toolchain import compile_native

BENCH = bundled_file("backend/bench/sketch/host.cpp").parents[1]
CODE = {".c", ".cc", ".cpp"}
HEADERS = {".h", ".hh", ".hpp", ".inc", ".ino", ".ipp", ".tpp"}
SKIPPED = {
    ".git",
    ".pio",
    ".vscode",
    "build",
    "examples",
    "extras",
    "node_modules",
    "test",
    "tests",
}
MAX_FILES = 2000
MAX_BYTES = 32 * 1024 * 1024
MAX_EXTRA = 16 * 1024 * 1024  # Radio frames of one 5 ms sample
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^">]+)[">]', re.M)
ENTRY = re.compile(r"\bvoid\s+(setup|loop)\s*\(")
FUNCTION = re.compile(
    r"^(?P<result>[A-Za-z_][\w:<>,\s*&]*?[\s*&])(?P<name>\w+)\s*\((?P<args>.*)\)$",
    re.S,
)
# Pins a board has, and the macro its own toolchain defines for user code.
BOARDS = {
    "teensy41": (54, "ARDUINO_TEENSY41"),
    "teensy40": (39, "ARDUINO_TEENSY40"),
    "esp32s3": (48, "ARDUINO_ESP32S3_DEV"),
    "esp32": (39, "ARDUINO_ESP32_DEV"),
    "pico": (29, "ARDUINO_RASPBERRY_PI_PICO"),
}
# Hardware serial ports that the virtual board offers, from Serial1.
SERIAL_PORTS = {"teensy41": 8, "teensy40": 7, "esp32s3": 2, "esp32": 2, "pico": 2}
# Pins that analogRead() can measure.
ADC_PINS = {
    "teensy41": {*range(14, 28), *range(38, 42)},
    "teensy40": {*range(14, 28)},
    "esp32s3": {*range(1, 21)},
    "esp32": {0, 2, 4, *range(12, 16), *range(25, 28), *range(32, 40)},
    "pico": {*range(26, 30)},
}
REQUEST = struct.Struct("<3I7f2i8fI")
REPLY = struct.Struct("<40I")
MODULES = (
    "gps_baud",
    "gps_sent",
    "gps_read",
    "gps_lost",
    "gps_ubx",
    "imu_baud",
    "imu_speed",
    "imu_sent",
    "imu_read",
    "imu_total",
    "imu_lost",
    "imu_zeroed",
    "imu_quaternions",
    "imu_offsets",
    "imu_rejected",
    "fram_written",
    "fram_read",
    "battery_reads",
    "flash_written",
    "flash_read",
    "flash_unerased",
    "flash_ignored",
)
NO_FIX, SAVE = 16, 32
# Operational limits in u-blox's MAX-M10S data sheet, and its hot start time.
GPS_LIMIT_G, GPS_LIMIT_M_S, GPS_RECOVERY_S = 4.0, 500.0, 1.0
BOOT_TICKS = 60  # About 0.3 s from the reset to setup(), an assumption.
MAX_RESTARTS = 5
POWER_CUT, SOFTWARE, WATCHDOG = 1, 2, 3
WARMUP = 10 * RATE  # Sketches often wait and average the ground pressure in setup().
# An igniter needs its current for a while. Assumed, and short for real flight code.
MIN_PULSE_US = 10_000
# Headers of the ESP32 core, and the file of the virtual board that stands for them.
ESP_HEADERS = {
    "EspSystem.h": (
        "freertos/FreeRTOS.h",
        "freertos/task.h",
        "freertos/queue.h",
        "freertos/semphr.h",
        "freertos/event_groups.h",
        "freertos/timers.h",
        "driver/gpio.h",
        "driver/ledc.h",
        "esp32-hal-ledc.h",
        "esp32-hal-timer.h",
        "esp_err.h",
        "esp_idf_version.h",
        "esp_log.h",
        "esp_mac.h",
        "esp_random.h",
        "esp_system.h",
        "esp_task_wdt.h",
        "esp_timer.h",
        "rom/rtc.h",
    ),
    "EspNetwork.h": (
        "IPAddress.h",
        "WiFi.h",
        "WiFiAP.h",
        "WiFiClient.h",
        "WiFiServer.h",
        "WiFiUdp.h",
        "esp_event.h",
        "esp_netif.h",
        "esp_now.h",
        "esp_wifi.h",
        "esp_wifi_types.h",
    ),
    "EspWeb.h": (
        "ArduinoOTA.h",
        "DNSServer.h",
        "ESPmDNS.h",
        "HTTPClient.h",
        "WebServer.h",
        "WiFiClientSecure.h",
        "WiFiMulti.h",
    ),
    "EspAsyncWeb.h": ("AsyncTCP.h", "ESPAsyncWebServer.h"),
    "EspBluetooth.h": (
        "BLE2901.h",
        "BLE2902.h",
        "BLE2904.h",
        "BLEAddress.h",
        "BLEAdvertisedDevice.h",
        "BLEAdvertising.h",
        "BLECharacteristic.h",
        "BLEClient.h",
        "BLEDevice.h",
        "BLERemoteCharacteristic.h",
        "BLEScan.h",
        "BLESecurity.h",
        "BLEServer.h",
        "BLEService.h",
        "BLEUUID.h",
        "BLEUtils.h",
        "esp32-hal-bt.h",
        "esp_bt.h",
        "esp_bt_device.h",
        "esp_bt_main.h",
        "esp_gap_ble_api.h",
    ),
    "EspNimble.h": ("NimBLEDevice.h",),
    "EspBtSerial.h": ("BluetoothSerial.h",),
}
ESP_DEFINES = ("-DESP32=1", "-DARDUINO_ARCH_ESP32=1", "-DCONFIG_IDF_TARGET_{0}=1")
EXECUTABLE = "uarc-sketch.exe" if sys.platform == "win32" else "uarc-sketch"


@dataclass
class Project:
    root: Path
    base: Path
    sketches: list[Path]
    sources: list[Path]
    files: list[Path]
    includes: list[Path] = field(default_factory=list)


def _walk(folder: Path) -> Iterator[Path]:
    for item in sorted(folder.iterdir()):
        if item.is_symlink():
            continue
        if item.is_dir():
            if item.name.lower() not in SKIPPED:
                yield from _walk(item)
        elif item.suffix.lower() in CODE | HEADERS:
            yield item


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")


def read_project(root: Path) -> Project:
    """Follow the Arduino and PlatformIO folder rules without changing anything."""
    root = root.resolve()
    if not root.is_dir():
        raise ValueError("코드 폴더를 찾을 수 없습니다. 폴더를 다시 선택하세요.")
    files = []
    for path in _walk(root):
        files.append(path)
        if len(files) > MAX_FILES:
            raise ValueError(
                "코드 폴더에 파일이 너무 많습니다. 스케치 폴더만 선택하세요."
            )
    if sum(path.stat().st_size for path in files) > MAX_BYTES:
        raise ValueError("코드 폴더에 파일이 너무 많습니다. 스케치 폴더만 선택하세요.")
    sketches = [p for p in files if p.parent == root and p.suffix.lower() == ".ino"]
    base = root
    if not sketches and (root / "src").is_dir():
        base = root / "src"
        sketches = [p for p in files if p.parent == base and p.suffix.lower() == ".ino"]
    sketches.sort(key=lambda p: (p.stem != root.name, p.name.lower()))
    inside = root / "src"
    sources = [
        p
        for p in files
        if p.suffix.lower() in CODE and (p.parent == base or inside in p.parents)
    ]
    entry = {
        name for p in (*sketches, *sources) for name in ENTRY.findall(_blank(_text(p)))
    }
    if entry != {"setup", "loop"}:
        raise ValueError(
            "setup()과 loop()가 있는 스케치를 찾지 못했습니다. .ino 파일이나 PlatformIO의 src가 바로 보이는 폴더를 선택하세요."
        )
    return Project(
        root=root,
        base=base,
        sketches=sketches,
        sources=sources,
        files=[p for p in files if root / "lib" not in p.parents],
        includes=[p for p in (base, inside, root / "include") if p.is_dir()],
    )


def _blank(text: str) -> str:
    """Hide comments, strings and directives but keep every position."""
    pattern = r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'"""

    def spaces(match):
        return re.sub(r"[^\n]", " ", match.group())

    text = re.sub(pattern, spaces, text, flags=re.S)
    return re.sub(r"^[ \t]*#(?:[^\n]*\\\n)*[^\n]*", spaces, text, flags=re.M)


def prototypes(text: str) -> tuple[int, list[str]]:
    """Declare a sketch's functions as the Arduino IDE does, before the first one."""
    code = _blank(text)
    found, first = [], len(text)
    depth = start = 0
    for position, char in enumerate(code):
        if char == "{":
            if depth == 0:
                raw = code[start:position]
                match = FUNCTION.match(raw.strip())
                if match and not re.search(
                    r"\b(?:template|operator|struct|class|enum|return|else)\b|=",
                    raw,
                ):
                    first = min(first, start + len(raw) - len(raw.lstrip()))
                    found.append(" ".join(raw.split()) + ";")
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                start = position + 1
        elif char == ";" and depth == 0:
            start = position + 1
    return first, found


def merge_sketches(sketches: list[tuple[str, str]]) -> str:
    text = "".join(f'#line 1 "{name}"\n{body.rstrip()}\n' for name, body in sketches)
    at, declared = prototypes(text)
    if not declared:
        return '#include "Arduino.h"\n' + text
    before = text[:at]
    line = before[before.rindex("#line") :].count("\n")
    name = re.findall(r'^#line 1 "([^"\n]*)"$', before, re.M)[-1]
    return (
        '#include "Arduino.h"\n'
        + before
        + "\n"
        + "\n".join(declared)
        + f'\n#line {line} "{name}"\n'
        + text[at:]
    )


def _arduino_folders() -> list[Path]:
    home = Path.home()
    return [
        home / part / "Arduino/libraries"
        for part in ("Documents", "OneDrive/Documents", "OneDrive/문서", ".")
    ]


def _library_folders(root: Path) -> Iterator[Path]:
    parents = [root / "lib", root / "libraries"]
    if (root / ".pio/libdeps").is_dir():
        parents += sorted((root / ".pio/libdeps").iterdir())
    for parent in (*parents, *_arduino_folders()):
        if parent.is_dir():
            yield from sorted(p for p in parent.iterdir() if p.is_dir())


def _library_layout(folder: Path) -> tuple[list[Path], list[Path]]:
    """Header folders and sources of an Arduino library, old or new layout."""
    if (folder / "src").is_dir():
        return [folder / "src"], [
            p for p in _walk(folder / "src") if p.suffix.lower() in CODE
        ]
    utility = folder / "utility"
    sources = [
        p
        for place in (folder, utility)
        if place.is_dir()
        for p in sorted(place.iterdir())
        if p.is_file() and p.suffix.lower() in CODE
    ]
    return [folder, *([utility] if utility.is_dir() else [])], sources


class Libraries:
    """Resolve headers to source libraries, project first, then installed ones."""

    def __init__(self, project: Project, store: LibraryStore | None):
        self.folders = list(_library_folders(project.root))
        self.store = store
        self.archives = (
            [
                (release, store.packages / release.sha256 / "source")
                for release in store.inventory().installed
            ]
            if store
            else []
        )
        self.used: list[Path] = []

    def find(self, header: str) -> bool:
        def holds(folder):
            return any(
                (place / header).is_file() for place in _library_layout(folder)[0]
            )

        if any(holds(folder) for folder in self.used):
            return True
        match = next((f for f in self.folders if holds(f)), None)
        if match is None:
            match = next((f for _, f in self.archives if holds(f)), None)
        if match is None:
            return False
        self.used.append(match)
        return True


def _defines(root: Path, board: str) -> list[str]:
    """Only plain -D options of platformio.ini reach the PC build."""
    path = root / "platformio.ini"
    if not path.is_file():
        return []
    parser = configparser.ConfigParser(
        strict=False, interpolation=None, inline_comment_prefixes=(";",)
    )
    try:
        parser.read_string(_text(path))
        environments = [s for s in parser.sections() if s.startswith("env:")]
        chosen = next(
            (
                s
                for s in environments
                if board in re.sub("[^a-z0-9]", "", parser.get(s, "board", fallback=""))
            ),
            environments[0] if environments else None,
        )
        flags = " ".join(
            parser.get(section, "build_flags", fallback="")
            for section in ("env", chosen)
            if section and parser.has_section(section)
        )
        words = shlex.split(flags)
    except (configparser.Error, ValueError):
        return []
    joined = re.findall(r"(?:^|\0)-D\0?([A-Za-z_]\w*(?:=[^\0]*)?)", "\0".join(words))
    return ["-D" + item for item in joined if not item.startswith(("UARC_", "ARDUINO"))]


def _copy(files: list[Path], root: Path, target: Path) -> None:
    for path in files:
        destination = target / path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(path.read_bytes())


def build_sketch(
    folder: Path,
    target: Path,
    cxx: str,
    board: str,
    pair: SensorPair,
    store: LibraryStore | None = None,
) -> str:
    """Compile a copy of the sketch into an empty folder. Return its source ID."""
    project = read_project(folder)
    shim, host, code = target / "shim", target / "host", target / "code"
    for place in (shim, host, target / "libraries"):
        place.mkdir(parents=True)
    for path in (BENCH / "sketch").iterdir():
        shutil.copyfile(path, (host if path.suffix == ".cpp" else shim) / path.name)
    for name in ("Arduino.h", "LoRaDevices.h", "SPI.h", "Wire.h"):
        shutil.copyfile(BENCH / "virtual" / name, shim / name)
    esp = board.startswith("esp32")
    for name, headers in ESP_HEADERS.items():
        for header in headers if esp else ():
            (shim / header).parent.mkdir(exist_ok=True)
            (shim / header).write_text(f'#include "{name}"\n', encoding="ascii")
    if not esp:  # Another board has no such header, so the compiler must say so.
        for name in (
            *ESP_HEADERS,
            "BluetoothRadio.h",
            "Phone.h",
            "Pipes.h",
            "Ticker.h",
            "WifiRadio.h",
        ):
            (shim / name).unlink()
    for name in ("Devices.h", "FlightRig.h", "SensorProfiles.h"):
        shutil.copyfile(BENCH / "virtual" / name, host / name)
    shutil.copyfile(BENCH / "drivers/FlightSensors.h", host / "FlightSensors.h")
    (host / "sensor_selection.inc").write_text(
        pair.selection().replace("flightBus.", "selection."), encoding="ascii"
    )
    _copy(project.files, project.root, code)
    digest = hashlib.sha256()
    for path in project.files:
        digest.update(path.relative_to(project.root).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    source_id = digest.hexdigest()

    def local(path):
        return "code/" + path.relative_to(project.root).as_posix()

    sources = [local(path) for path in project.sources]
    if project.sketches:
        (target / "sketch.cpp").write_text(
            merge_sketches([(local(p), _text(p)) for p in project.sketches]),
            encoding="utf-8",
        )
        sources.append("sketch.cpp")

    # Follow includes from the user's code into libraries, then between those.
    libraries = Libraries(project, store)
    provided = {p.relative_to(shim).as_posix() for p in shim.rglob("*.h")}
    waiting = list(project.files)
    seen, missing, includes = set(), [], []
    copied = 0
    while waiting:
        for header in INCLUDE.findall(_text(waiting.pop())):
            if header in seen or header in provided:
                continue
            seen.add(header)
            if ".." in Path(header).parts:
                continue  # Relative to its own file, so it names no library.
            if any((place / header).is_file() for place in project.includes):
                continue
            if not libraries.find(header):
                missing.append(header)
            for library in libraries.used[copied:]:
                place = target / "libraries" / str(copied)
                copied += 1
                release = next((r for r, f in libraries.archives if f == library), None)
                if release and store:
                    unpack(store.archive(release), place)  # Never the loose files.
                else:
                    _copy(list(_walk(library)), library, place)
                folders, items = _library_layout(place)
                includes += [f"-I{p.relative_to(target).as_posix()}" for p in folders]
                sources += [p.relative_to(target).as_posix() for p in items]
                waiting += [p for f in folders for p in _walk(f)]
    options = [
        cxx,
        "-std=gnu++17",
        "-O1",
        "-w",
        "-fpermissive",
        "-pthread",
        "-DUARC_OFFLINE=1",
        "-DUARC_SKETCH=1",
        f'-DUARC_SOURCE_ID="{source_id}"',
        "-DARDUINO=10819",
        f"-D{BOARDS[board][1]}=1",
        *(item.format(board.upper()) for item in ESP_DEFINES if esp),
        *_defines(project.root, board),
        "-Ishim",
        *(f"-I{local(p).rstrip('/.')}" for p in project.includes),
        *includes,
        "-include",
        "Arduino.h",
    ]

    def compile_one(item):
        index, source = item
        return compile_native(
            [*options, "-x", "c++", "-c", source, "-o", f"{index}.o"], target
        )

    sources.insert(0, "host/host.cpp")
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        built = list(pool.map(compile_one, enumerate(sources)))
    errors = "\n".join(item.stderr for item in built if item.returncode)
    if not errors:
        objects = [f"{index}.o" for index in range(len(sources))]
        static = ["-static"] if sys.platform == "win32" else []
        linked = compile_native(
            [cxx, "-pthread", *objects, "-o", EXECUTABLE, *static], target
        )
        errors = linked.stderr if linked.returncode else ""
    if errors:
        raise CompileError(explain(errors, missing))
    return source_id


def explain(output: str, missing: list[str]) -> str:
    """Put the likely cause first, then the compiler's own first errors."""
    header = re.search(
        r"(?:fatal error: )'?([^\s:']+)'?(?:: No such| file not found)", output
    )
    lines = [line for line in output.splitlines() if "error" in line][:8]
    detail = "\n".join(lines) or output[-1500:]
    if header and header[1] in missing:
        return (
            f"{header[1]} 라이브러리가 없습니다. 아래 ‘가상 하드웨어 · 라이브러리’에서 설치하거나 코드 폴더의 lib에 넣으세요."
            + "\n"
            + detail
        )
    return "PC용으로 컴파일하지 못했습니다." + "\n" + detail


def _radio_settings(mcu: McuSettings, index: int, linked: bool = False) -> str:
    """The stored setup of one radio for the virtual board."""
    radio = mcu.radios[index]
    values: dict[str, object] = {
        "port": radio.serial,
        "cs": radio.cs_pin,
        "irq": radio.irq_pin,
        "irq2": radio.irq2_pin,
        "reset": radio.reset_pin,
        "busy": radio.busy_pin,
        "ce": radio.ce_pin,
        "pa": int(radio.model == "nrf24pa"),
        "model": radio.model,
        "baud": radio.baud,
        "m0": radio.m0_pin,
        "m1": radio.m1_pin,
        "aux": radio.aux_pin,
        "channel": radio.channel,
        "network": radio.network,
        "air": radio.air_rate,
        "address": radio.address,
        "key": radio.key,
        "fixed": int(radio.fixed),
    }
    if radio.model.startswith("xbee3"):
        values |= {
            "serial": "0x" + mcu.radio_serial(index),
            "to": "0x" + radio.destination,
            "api": radio.api,
            "output": radio.output,
            "pro": int(radio.model.startswith("xbee3pro")),
            "zigbee": int(radio.model.endswith("zb")),
            "coordinator": int(radio.coordinator),
            "linked": int(linked),
        }
    return ";".join(f"{k}={v}" for k, v in values.items() if v is not None)


@contextmanager
def connect_sketch(
    folder: Path,
    source_id: str,
    mcu: McuSettings,
    log: Path,
    launch: datetime,
    *,
    store: Path | None = None,
    cause: int = 0,
    elapsed_s: int = 0,
    linked: bool = False,
) -> Iterator[Bench]:
    exe = folder / EXECUTABLE
    hello = f"UARC-SKETCH/2 {PERIOD_US} {source_id}\n".encode("ascii")

    def pin(value):
        return "" if value is None else str(value)

    settings = {
        "UARC_SERIAL_LOG": str(log),
        "UARC_STORE": str(store or ""),
        "UARC_REBOOT": str(cause),
        "UARC_DEPLOY": ",".join(map(str, [*mcu.deploy_pins, *mcu.main_pins])),
        "UARC_MAIN_FROM": str(len(mcu.deploy_pins)),
        "UARC_DEPLOY_LEVEL": str(int(mcu.deploy_level == "high")),
        "UARC_ARM": pin(mcu.arm_pin),
        "UARC_ARM_LEVEL": str(int(mcu.arm_level == "high")),
        "UARC_LAUNCH": pin(mcu.launch_pin),
        "UARC_LAUNCH_LEVEL": str(int(mcu.launch_level == "high")),
        "UARC_NOSE": mcu.nose_axis,
        "UARC_GPS": pin(mcu.gps_serial),
        "UARC_GPS_MODEL": mcu.gps_model,
        "UARC_GPS_BAUD": str(mcu.gps_baud),
        "UARC_GPS_TIME": str(int(launch.timestamp()) - WARMUP // RATE + elapsed_s),
        **{
            f"UARC_RADIO{i}": _radio_settings(mcu, i, linked)
            for i in range(len(mcu.radios))
        },
        "UARC_IMU_CS": pin(mcu.imu_cs_pin),
        "UARC_GYRO_CS": pin(mcu.gyro_cs_pin),
        "UARC_BARO_CS": pin(mcu.baro_cs_pin),
        "UARC_FLASH_CS": pin(mcu.flash_cs_pin),
        "UARC_PHONE": mcu.phone,
        "UARC_PHONE_PATH": mcu.phone_path,
        "UARC_PHONE_TEXT": mcu.phone_text,
        "UARC_MAC": mcu.base_mac.replace(":", ""),
        "UARC_IMU": pin(mcu.imu_serial),
        "UARC_IMU_BAUD": str(mcu.imu_baud),
        "UARC_IMU_SETUP": mcu.imu_setup,
        "UARC_FRAM": pin(mcu.fram_address),
        "UARC_BATTERY": ",".join(map(str, mcu.battery_pins)),
        "UARC_BATTERY_MV": str(round(1000 * mcu.battery_v / mcu.battery_divider)),
    }
    size = REPLY.size + CRC.size

    def extra(reply: bytes) -> int:
        size = REPLY.unpack_from(reply)[-1]
        # Broken memory in the sketch can claim any size. Board.exchange reports it.
        return size if size <= MAX_EXTRA else 0

    with _native(exe, hello, size=size, settings=settings, tail=extra) as exchange:
        yield Bench(source_id, exchange, "native", offline=True)


class SketchError(RuntimeError):
    """The sketch stopped answering. The message is for the user."""


@dataclass
class Reply:
    """What one board did within one 5 ms sample."""

    active: int
    fired: int
    commands: int
    first_us: int
    main_us: int
    pulse_us: int
    main_pulse_us: int
    restart: int
    tasks: int
    stalled: int
    loops: int
    bus_reads: int
    bus_nacks: int
    nack_address: int
    modules: dict
    frames: list[Frame]


class Board:
    """One simulated board. A reboot ends its process and starts a new one."""

    def __init__(self, folder, source_id, mcu, log, launch, name="코드", linked=False):
        self.arguments = folder, source_id, mcu, log, launch
        self.name, self.linked = name, linked
        self.store = folder / f"{uuid4().hex}.store"
        self.restarts = self.pause = self.cause = 0
        self.bench = Bench(source_id, bytes, "native", offline=True)
        self._session = None

    def __enter__(self):
        self._start(0)
        return self

    def __exit__(self, *_):
        self._stop()
        self.store.unlink(missing_ok=True)

    def _start(self, seq):
        self._session = connect_sketch(
            *self.arguments,
            store=self.store,
            cause=self.cause,
            elapsed_s=seq // RATE,
            linked=self.linked,
        )
        self.bench = self._session.__enter__()

    def _stop(self):
        if self._session is not None:
            session, self._session = self._session, None
            session.__exit__(None, None, None)

    def reboot(self, cause):
        """Turn the board off. It starts again after its boot time."""
        self._stop()
        self.cause, self.pause = cause, BOOT_TICKS

    def exchange(
        self, seq, flags, sample, position, attitude, frames=(), *, cut=False
    ) -> Reply | None:
        """One sample. None while the board starts. A cut takes its power afterwards."""
        if self.pause:
            self.pause -= 1
            if self.pause:
                return None
            self._start(seq)
        air = pack(list(frames))
        flags |= SAVE if cut else 0
        packet = REQUEST.pack(
            0x31435255, seq, flags, *sample, *position, *attitude, len(air)
        )
        packet += CRC.pack(zlib.crc32(packet))
        try:
            data = self.bench.exchange(packet + air)
        except TimeoutError as error:
            raise SketchError(
                f"{self.name}가 2초 넘게 응답하지 않았습니다. delay()나 센서 읽기가 없는 무한 반복이 있는지 확인하세요."
            ) from error
        except OSError:
            data = b""
        size = REPLY.size + CRC.size
        if len(data) < size:
            raise SketchError(self._crash())
        values = REPLY.unpack_from(data)
        if (
            values[0] != 0x31534255
            or values[1] != seq
            or len(data) != size + values[-1]
            or CRC.unpack_from(data, REPLY.size)[0] != zlib.crc32(data[: REPLY.size])
        ):
            raise RuntimeError(f"Unexpected sketch reply at tick {seq}.")
        head = 16
        modules: dict = dict(zip(MODULES, values[head:-2], strict=True))
        count = values[-2]
        modules["radios"] = [
            dict(
                zip(
                    STATS,
                    STATS_FORMAT.unpack_from(data, size + i * STATS_FORMAT.size),
                    strict=True,
                )
            )
            for i in range(count)
        ]
        esp = self.arguments[2].board.startswith("esp32")
        modules["phone"] = modules["radios"].pop() if esp else {}
        _, _, active, fired, commands, first, main, *rest = values[:head]
        reply = Reply(
            active,
            fired,
            commands,
            first,
            main,
            *rest,
            modules=modules,
            frames=unpack_frames(data[size + count * STATS_FORMAT.size :]),
        )
        if cut:
            self.reboot(POWER_CUT)
        elif reply.restart:
            self.restarts += 1
            if self.restarts > MAX_RESTARTS:
                raise SketchError(
                    f"{self.name}가 스스로 {MAX_RESTARTS}번 넘게 다시 시작했습니다. ESP.restart()와 워치독 시간을 확인하세요."
                )
            self.reboot(reply.restart + 1)
        return reply

    def _crash(self):
        """The board's own last words, when it left some."""
        log = self.arguments[3]
        text = log.read_text("utf-8", "replace") if log.is_file() else ""
        cause = [line[7:] for line in text.splitlines() if line.startswith("[UARC] ")]
        message = (
            f"{self.name}가 실행 중에 멈췄습니다. 배열 범위와 포인터를 확인하세요."
        )
        return message + (
            f"\n{cause[-1]}" if cause and "reboot" not in cause[-1] else ""
        )


class SketchLoop(ControlLoop):
    """Drive a sketch. Its only visible decision is the voltage on a deploy pin."""

    warmup = WARMUP
    # The virtual sensors clip at the range that the code sets in their registers.
    accel_limit_g = gyro_limit_dps = float("inf")

    def __init__(self, board: Board, armed, environment):
        super().__init__(board.bench, realtime=False, armed=armed)
        self.board = board
        self.place = environment.latitude, environment.longitude
        self.motion = (0.0, 0.0, environment.elevation, 0.0, 0.0, 0.0)
        self.attitude = (1.0, 0.0, 0.0, 0.0)
        self.fix_after = 0
        self.main_time = None
        self.suite: SensorSuite | None = None
        self.reboot_when = None
        self.rebooted_s = None
        self.tasks = self.stalled = 0
        self.modules = {**dict.fromkeys(MODULES, 0), "radios": [], "phone": {}}
        self.incoming: list[Frame] = []

    def pad_samples(self, still, env):
        if self.suite is None:
            return super().pad_samples(still, env)
        gravity = env.gravity(env.elevation) / 9.80665
        # The fixture stands upright. Turn its gravity to the rail and keep the noise.
        lean = (0.0, *still[1:3], still[3] - gravity, 0.0, 0.0, 0.0)
        return [
            tuple(a + b for a, b in zip(sample, lean, strict=True))
            for sample in ground_samples(self.suite, env, self.warmup)
        ]

    def released(self, index):
        return (self.command_time, self.main_time)[index] is not None

    def on_tick(self, t, state, sensors, env):
        self.motion = tuple(map(float, state[:6]))
        self.attitude = tuple(map(float, state[6:10]))
        super().on_tick(t, state, sensors, env)

    def _position(self, seq, force):
        """What the GPS receiver would report, and whether it still can."""
        east, north, altitude, *speed = self.motion
        if hypot(*force) > GPS_LIMIT_G or hypot(*speed) > GPS_LIMIT_M_S:
            self.fix_after = seq + int(GPS_RECOVERY_S * RATE)
        latitude = self.place[0] + degrees(north / EARTH_RADIUS_M)
        longitude = self.place[1] + degrees(
            east / (EARTH_RADIUS_M * max(cos(radians(self.place[0])), 1e-6))
        )
        longitude = (longitude + 180) % 360 - 180
        fix = 0 if seq >= self.fix_after else NO_FIX
        return fix, (round(latitude * 1e7), round(longitude * 1e7), altitude, *speed)

    def _exchange(self, sample, height, velocity):
        seq = len(self.rows)
        time_s = (seq - self.warmup) / RATE
        fix, position = self._position(seq, sample[1:4])
        flags, sample, _, _ = self._input(sample)
        cut = bool(
            self.reboot_when
            and self.rebooted_s is None
            and self.reboot_when(self, time_s, velocity)
        )
        if cut:
            self.rebooted_s = time_s
        reply = self.board.exchange(
            seq, flags | fix, sample, position, self.attitude, self.incoming, cut=cut
        )
        last = self.rows[-1] if self.rows else {}
        if reply:
            self.modules = reply.modules
            self.tasks = max(self.tasks, reply.tasks)
            self.stalled |= reply.stalled
            if reply.pulse_us >= MIN_PULSE_US and self.command_time is None:
                self.command_time = time_s
            if reply.main_pulse_us >= MIN_PULSE_US and self.main_time is None:
                self.main_time = time_s
        self.rows.append(
            {
                "seq": seq,
                "flags": flags,
                "time_s": time_s,
                "height_agl_m": height,
                "vz_m_s": velocity,
                "pressure_pa": sample[0],
                "ax_g": sample[1],
                "ay_g": sample[2],
                "az_g": sample[3],
                "gx_dps": sample[4],
                "gy_dps": sample[5],
                "gz_dps": sample[6],
                "running": int(reply is not None),
                "active_pins": reply.active if reply else 0,
                "fired_pins": last.get("fired_pins", 0) | (reply.fired if reply else 0),
                "commands": reply.commands if reply else last.get("commands", 0),
                "loops": reply.loops if reply else last.get("loops", 0),
                "bus_reads": reply.bus_reads if reply else last.get("bus_reads", 0),
                "bus_nacks": reply.bus_nacks if reply else last.get("bus_nacks", 0),
                "nack_address": reply.nack_address
                if reply
                else last.get("nack_address", 0),
            }
        )
        return reply

    def observe_ground(self, flight, samples):
        """The landing itself ends a sketch flight."""

    def report(self, flight):
        summary = summarize_flight(flight)
        peak = summary["apogee_time_s"]
        offset = None
        if self.command_time is not None and peak is not None:
            row = next(r for r in self.rows if r["time_s"] >= self.command_time)
            # An early release brings the peak forward. Compare it with the peak
            # that the remaining climb would have reached without a parachute.
            offset = (
                -row["vz_m_s"] / 9.80665
                if row["vz_m_s"] > 0
                else self.command_time - peak
            )
        opened = None
        if self.main_time is not None:
            opened = next(r for r in self.rows if r["time_s"] >= self.main_time)
        return {
            "flight": summary,
            "command_time_s": self.command_time,
            "offset_s": offset,
            "main_time_s": self.main_time,
            "main_height_m": opened and opened["height_agl_m"],
            "main_speed_m_s": opened and opened["vz_m_s"],
        }


class LinkLoop(SketchLoop):
    """The rocket's flight with a second board, the ground station, on the air."""

    def __init__(self, board, armed, environment, ground: Board, air: Air):
        super().__init__(board, armed, environment)
        self.ground, self.air = ground, air
        elevation = environment.elevation + air.up
        self.still = (environment.pressure(elevation), 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        self.ground_place = (
            round(air.station.latitude * 1e7),
            round(air.station.longitude * 1e7),
            elevation,
            0.0,
            0.0,
            0.0,
        )
        self.ground_modules = self.modules
        self.ground_tasks = 0

    def _exchange(self, sample, height, velocity):
        seq = len(self.rows)
        time_s = (seq - self.warmup) / RATE
        self.incoming, heard = self.air.deliver(seq * PERIOD_US, time_s, self.motion)
        reply = super()._exchange(sample, height, velocity)
        # Its counters also start at the launch, although nothing tells its code.
        flags = 2 if seq >= self.warmup else 0
        answer = self.ground.exchange(
            seq, flags, self.still, self.ground_place, (1.0, 0.0, 0.0, 0.0), heard
        )
        if reply:
            self.air.send(reply.frames, True)
        if answer:
            self.air.send(answer.frames, False)
            self.ground_modules = answer.modules
            self.ground_tasks = max(self.ground_tasks, answer.tasks)
        return reply


PAD_CASES = ("pad", "launch_flicker")
LINK_SHARE = 0.8
REFUSED = {
    "family": "무선 모듈 종류가 다름",
    "channel": "채널이 다름",
    "rate": "전파 속도가 다름",
    "network": "네트워크 ID가 다름",
    "key": "암호 키가 다름",
    "address": "주소가 다름",
    "deaf": "수신 상태가 아님",
    "busy": "송신하는 중이었음",
    "format": "패킷 형식이 다름",
}
RADIO_NAMES = {
    "e220": "E220",
    "e22": "E22",
    "e32": "E32",
    "hc12": "HC-12",
    "sik": "SiK",
    "xbee3": "XBee 3",
    "xbee3pro": "XBee 3 PRO",
    "xbee3zb": "XBee 3 Zigbee",
    "xbee3prozb": "XBee 3 PRO Zigbee",
    "rylr998": "RYLR998",
    "sx1276": "SX1276 LoRa",
    "sx1262": "SX1262 LoRa",
    "nrf24": "nRF24L01+",
    "nrf24pa": "nRF24L01+ PA+LNA",
}


def wait_on_pad(config, loop: SketchLoop, seconds: int) -> dict:
    """Armed on the pad with sensor noise, and no launch."""
    _, environment = build_simulation(config)
    ticks = seconds * RATE
    loop.warmup = ticks + 1
    for sample in ground_samples(config.flight.sensors, environment, ticks):
        loop._exchange(tuple(sample), 0.0, 0.0)
    return {
        "flight": None,
        "command_time_s": loop.command_time,
        "offset_s": None,
        "main_time_s": loop.main_time,
        "main_height_m": None,
        "main_speed_m_s": None,
    }


def cases(mcu: McuSettings):
    """Name, armed, and the sensor fault of every sketch test."""
    yield "nominal", True, None
    yield "pad", True, None
    if mcu.arm_pin is not None:
        yield "unarmed", False, None
    yield "imu_gap", True, "imu_gap"
    yield "baro_gap", True, "baro_gap"
    yield "reboot_climb", True, None
    if mcu.main_pins:
        yield "reboot_descent", True, None
    if mcu.arm_pin is not None:
        yield "arm_flicker", True, None
    if mcu.launch_pin is not None:
        yield "launch_flicker", True, None


def coasting(loop, time_s, velocity):
    """True once the motor has pushed and the rocket has lost a third of its speed."""
    loop.top_speed = max(getattr(loop, "top_speed", 0.0), velocity)
    return time_s > 0.5 and 5 < velocity < loop.top_speed * 2 / 3


def descending(loop, time_s, _velocity):
    """True two seconds after the first parachute, while the main one still waits."""
    return loop.command_time is not None and time_s > loop.command_time + 2


def flicker(signal: int, starts_s: tuple[float, ...], ticks: int = 10):
    """Invert a signal wire for 50 ms at each of these times after the launch."""

    def transform(seq, flags, sample):
        time = seq - FAULT_ORIGIN
        for start in starts_s:
            if 0 <= time - round(start * RATE) < ticks:
                flags ^= signal
        return flags, sample

    return transform


def launch_time(environment) -> datetime:
    """UTC launch time of the design, or a fixed one when it has none."""
    date = environment.date
    if date is None:
        return datetime(2026, 1, 1, 3, tzinfo=UTC)
    moment = date if isinstance(date, datetime) else datetime(*date)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(environment.timezone))
    return moment.astimezone(UTC)


def run_case(name, armed, fault, build, source_id, config, mcu, log):
    launch = launch_time(config.environment)
    with Board(build, source_id, mcu, log, launch) as board:
        loop = SketchLoop(board, armed, config.environment)
        loop.suite = config.flight.sensors
        loop.parachutes = len(config.rocket.parachutes)
        if fault:
            loop.transform = fault_transform(fault)
        if name == "arm_flicker":
            loop.transform = flicker(1, (0.3, 0.8, 1.5, 3.0))
        if name == "launch_flicker":  # The pad wait ends where a launch would be.
            loop.transform = flicker(2, (-45.0, -30.0, -15.0))
        loop.reboot_when = {
            "reboot_climb": coasting,
            "reboot_descent": descending,
        }.get(name)
        if name in PAD_CASES:
            result = wait_on_pad(config, loop, seconds=60)
        else:
            result = verify_flight(config, loop)
    result |= {
        "modules": loop.modules,
        "tasks": loop.tasks,
        "stalled": loop.stalled,
        "restarts": board.restarts,
        "rebooted_s": loop.rebooted_s,
    }
    return result, loop.rows


def run_link(rocket, ground, station, config, launch):
    """Fly once with both boards. Each is (build, source ID, settings, log)."""
    with (
        Board(*rocket, launch, name="로켓 코드", linked=True) as board,
        Board(*ground, launch, name="지상국 코드", linked=True) as other,
    ):
        _, environment = build_simulation(config)
        air = Air(station, environment)
        loop = LinkLoop(board, True, environment, other, air)
        loop.suite = config.flight.sensors
        loop.parachutes = len(config.rocket.parachutes)
        result = verify_flight(config, loop)
    result |= {
        "modules": loop.modules,
        "ground": loop.ground_modules,
        "tasks": loop.tasks,
        "ground_tasks": loop.ground_tasks,
        "restarts": board.restarts,
        "ground_restarts": other.restarts,
        "air": air,
    }
    return result, loop.rows


def _total(modules: dict, key: str) -> int:
    return sum(radio[key] for radio in modules["radios"])


def judge_link(result: dict) -> list[str]:
    """Why the ground station did not get the rocket's data, most basic cause first."""
    down, back = result["air"].down, result["air"].back
    here, there = result["ground"], result["modules"]
    issues = []
    refused = max(
        REFUSALS, key=lambda reason: _total(here, reason) + _total(there, reason)
    )
    if not down.sent:
        # A Zigbee module that the other one turns away never sends any data.
        known = _total(here, refused) + _total(there, refused)
        issues.append(
            f"link_{refused}"
            if known
            else "link_rocket_asleep"
            if _total(there, "asleep")
            else "link_rocket_silent"
        )
    elif not down.reached:
        issues.append("link_out_of_range")
    elif not _total(here, "heard"):
        worst = max(REFUSALS, key=lambda reason: _total(here, reason))
        silent = not here["radios"] or not _total(here, worst)
        issues.append("link_no_radio" if silent else f"link_{worst}")
    else:
        used = [r for r in here["radios"] if r["heard"]]
        if not any(r["baud"] for r in used):
            issues.append("link_not_opened")
        elif all(r["wrong_speed"] for r in used):
            issues.append("link_baud")
        elif not any(r["taken"] for r in used):
            issues.append("link_not_read")
        if _total(here, "heard") < LINK_SHARE * down.sent:
            issues.append("link_loss")
    if back.sent and not _total(there, "heard"):
        issues.append("link_no_uplink")
    return issues


def describe_link(result: dict) -> list[str]:
    down, back = result["air"].down, result["air"].back
    here, there = result["ground"], result["modules"]
    heard = _total(here, "heard")
    lines = [f"로켓이 보낸 {down.sent}개 중 {heard}개를 지상국이 받음"]
    if down.weakest_dbm is not None:
        lines.append(
            f"전파가 닿은 가장 먼 거리 {down.farthest_m:.0f} m · 가장 약한 신호 {down.weakest_dbm:.0f} dBm · 수신 한계까지 {down.margin_db:.0f} dB"
        )
        lines.append(f"전파가 닿지 않은 가장 긴 시간 {down.longest_gap_s:.1f} s")
    if down.sent > down.reached:
        lines.append(f"거리가 멀어 닿지 않은 전송 {down.sent - down.reached}개")
    for reason in REFUSALS:
        if count := _total(here, reason):
            lines.append(f"지상국이 받지 못한 전송 {count}개 · {REFUSED[reason]}")
    if back.sent:
        lines.append(
            f"지상국이 보낸 {back.sent}개 중 {_total(there, 'heard')}개를 로켓이 받음"
        )
    if _total(here, "unread"):
        lines.append(f"지상국 수신 버퍼가 넘쳐 {_total(here, 'unread')}바이트를 잃음")
    return lines


def judge_modules(modules: dict, mcu: McuSettings) -> list[str]:
    """Serial modules that the user wired but the code cannot use in flight."""
    issues = []
    if mcu.gps_serial is not None and not modules["gps_read"]:
        baud = modules["gps_baud"]
        issues.append(
            "gps_not_started"
            if not baud
            else "gps_baud"
            if baud != mcu.gps_baud
            else "gps_not_read"
        )
    for index in range(len(mcu.radios)):
        radio = modules["radios"][index]
        if radio["packets"]:
            continue
        issues.append(
            "lora_not_started"
            if not radio["baud"]
            else "lora_baud"
            if radio["garbled"]
            else "lora_asleep"
            if radio["asleep"]
            else "lora_not_sent"
        )
    if mcu.imu_serial is not None and not modules["imu_read"]:
        issues.append(
            "ebimu_not_started"
            if not modules["imu_baud"]
            else "ebimu_baud"
            if modules["imu_baud"] != modules["imu_speed"]
            else "ebimu_not_read"
        )
    if modules["flash_unerased"]:
        issues.append("flash_unerased")
    if modules["flash_ignored"]:
        issues.append("flash_ignored")
    return issues + judge_phone(modules, mcu)


def judge_phone(modules: dict, mcu: McuSettings) -> list[str]:
    phone = modules["phone"]
    if mcu.phone == "none" or not phone or phone["heard"]:
        return []
    if not phone["baud"]:
        return ["phone_not_joined"]
    return ["phone_refused" if phone["format"] else "phone_silent"]


def describe_phone(modules: dict, mcu: McuSettings) -> list[str]:
    phone = modules["phone"]
    if mcu.phone == "none" or not phone:
        return []
    if mcu.phone != "web":
        return [
            f"가상 휴대폰: 블루투스로 {phone['heard']}번, {phone['heard_bytes']}바이트를 받음"
        ]
    lines = [
        f"가상 휴대폰: 웹페이지를 {phone['packets']}번 요청해 {phone['heard']}번, {phone['heard_bytes']}바이트를 받음"
    ]
    if phone["format"]:
        lines.append(
            f"가상 휴대폰: 코드가 제공하지 않는 웹페이지 요청 {phone['format']}번"
        )
    return lines


def describe_modules(modules: dict, mcu: McuSettings) -> list[str]:
    """Measured use of the wired serial modules from the launch to the landing."""
    lines = []
    if mcu.gps_serial is not None:
        sent = modules["gps_sent"]
        lines.append(
            f"GPS 문장 {sent}개 중 {min(sent, modules['gps_read'])}개를 온전히 읽음"
        )
        if modules["gps_lost"]:
            lines.append(f"GPS 수신 버퍼가 넘쳐 {modules['gps_lost']}바이트를 잃음")
        if modules["gps_ubx"]:
            lines.append("GPS에 보낸 UBX 설정 명령에는 응답하지 않음")
    for index, radio in enumerate(modules["radios"]):
        wired = index < len(mcu.radios)
        if not wired and not radio["packets"]:
            continue  # The ESP32's own radio, unused.
        own = ("ESP32 WiFi", "ESP32 블루투스")
        name = (
            RADIO_NAMES[mcu.radios[index].model]
            if wired
            else own[index - len(mcu.radios)]
        )
        lines.append(
            f"{name}: {radio['bytes']}바이트를 {radio['packets']}번에 나눠 보냄"
        )
        if radio["lost"]:
            lines.append(
                f"{name}: 전송 속도보다 많이 보내 {radio['lost']}바이트를 잃음"
            )
        if radio["acked"] + radio["failed"]:
            lines.append(f"{name}: 상대가 받았다고 확인한 전송 {radio['acked']}개")
    if mcu.imu_serial is not None:
        lines.append(
            f"EBIMU 자료 {modules['imu_sent']}개 중 {modules['imu_read']}개를 온전히 읽음"
        )
        if modules["imu_lost"]:
            lines.append(f"EBIMU 수신 버퍼가 넘쳐 {modules['imu_lost']}바이트를 잃음")
        if modules["imu_rejected"]:
            lines.append(f"EBIMU가 거부한 명령 {modules['imu_rejected']}개")
        if modules["imu_zeroed"]:
            lines.append("EBIMU의 지자기, 속도, 거리 값은 계산하지 않아 0으로 보냄")
        if modules["imu_quaternions"]:
            lines.append("EBIMU 쿼터니언의 부호 규약은 제조사 자료로 확인하지 못함")
        if modules["imu_offsets"]:
            lines.append("EBIMU의 자세 원점 변경(cmo)은 반영하지 않음")
    if mcu.fram_address is not None:
        lines.append(
            f"FRAM에 {modules['fram_written']}바이트를 쓰고 {modules['fram_read']}바이트를 읽음"
        )
    if mcu.flash_cs_pin is not None:
        lines.append(
            f"SPI 플래시에 {modules['flash_written']}바이트를 쓰고 {modules['flash_read']}바이트를 읽음"
        )
    lines += describe_phone(modules, mcu)
    if mcu.battery_pins:
        lines.append(
            f"배터리 측정 핀에 {mcu.battery_v / mcu.battery_divider:.2f} V를 넣음. 코드가 {modules['battery_reads']}번 읽음"
        )
    return lines


def judge(
    name: str,
    result: dict,
    rows: list[dict],
    mcu: McuSettings,
    main_height_m: float | None = None,
) -> list[str]:
    """Return the unmet checks of one case, as keys of labels.ISSUES."""
    fired, main = result["command_time_s"], result["main_time_s"]
    signals = rows[-1]["fired_pins"]  # Also those too short for an igniter.
    drogues = (1 << len(mcu.deploy_pins)) - 1
    issues = []
    if not rows[-1]["bus_reads"] and not result["modules"]["imu_total"]:
        issues.append("no_sensor_read")
    if name == "nominal":
        issues += judge_modules(result["modules"], mcu)
    if result["stalled"] or result["restarts"]:
        issues.append("restarted" if result["restarts"] else "watchdog_stall")
    if name in (*PAD_CASES, "unarmed"):
        return [*issues, *(["fired_when_safe"] if signals else [])]
    if name.startswith("reboot") and result["rebooted_s"] is None:
        issues.append("not_rebooted")
    if any(row["fired_pins"] for row in rows if row["time_s"] < 0):
        return [*issues, "fired_before_launch"]
    if fired is None:
        return [*issues, "pulse_short" if signals & drogues else "not_fired"]
    if not result["flight"]["landed"]:
        issues.append("flight_incomplete")
    offset = result["offset_s"]
    if offset is None or not mcu.earliest_s <= offset <= mcu.latest_s:
        issues.append("apogee_window")
    if main_height_m is not None:
        if main is None:
            issues.append("pulse_short" if signals & ~drogues else "main_not_fired")
        else:
            if main < fired or result["main_speed_m_s"] > 0:
                issues.append("main_early")
            if abs(result["main_height_m"] - main_height_m) > mcu.main_tolerance_m:
                issues.append("main_height")
    return issues
