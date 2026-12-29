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
from functools import partial
from math import cos, degrees, hypot, radians
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import bundled_file
from app.schemas.firmware import McuSettings
from app.simulation.engine import build_simulation, summarize_flight
from app.terrain import EARTH_RADIUS_M

from .assessment import fault_transform
from .bench_build import CompileError
from .firmware_sensors import SensorPair
from .flight import ControlLoop, ground_samples, verify_flight
from .libraries import LibraryStore
from .library_archive import unpack
from .link import CRC, PERIOD_US, RATE, Bench, _native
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
REQUEST = struct.Struct("<3I7f2i4f")
REPLY = struct.Struct("<21I")
MODULES = (
    "gps_baud",
    "gps_sent",
    "gps_read",
    "gps_lost",
    "gps_ubx",
    "lora_baud",
    "lora_bytes",
    "lora_packets",
    "lora_lost",
    "lora_garbled",
    "lora_asleep",
)
NO_FIX = 16
# Operational limits in u-blox's MAX-M10S data sheet, and its hot start time.
GPS_LIMIT_G, GPS_LIMIT_M_S, GPS_RECOVERY_S = 4.0, 500.0, 1.0
WARMUP = 10 * RATE  # Sketches often wait and average the ground pressure in setup().
NOT_FIRED = 0xFFFFFFFF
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
    for place in (shim, host):
        place.mkdir(parents=True)
    for path in (BENCH / "sketch").iterdir():
        shutil.copyfile(path, (host if path.suffix == ".cpp" else shim) / path.name)
    for name in ("Arduino.h", "SPI.h", "Wire.h"):
        shutil.copyfile(BENCH / "virtual" / name, shim / name)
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
    provided = {p.name for p in shim.iterdir()}
    waiting = list(project.files)
    seen, missing, includes = set(), [], []
    copied = 0
    while waiting:
        for header in INCLUDE.findall(_text(waiting.pop())):
            if header in seen or header in provided:
                continue
            seen.add(header)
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


@contextmanager
def connect_sketch(
    folder: Path, source_id: str, mcu: McuSettings, log: Path, launch: datetime
) -> Iterator[Bench]:
    exe = folder / EXECUTABLE
    hello = f"UARC-SKETCH/1 {PERIOD_US} {source_id}\n".encode("ascii")

    def pin(value):
        return "" if value is None else str(value)

    settings = {
        "UARC_SERIAL_LOG": str(log),
        "UARC_DEPLOY": ",".join(map(str, mcu.deploy_pins)),
        "UARC_DEPLOY_LEVEL": str(int(mcu.deploy_level == "high")),
        "UARC_ARM": pin(mcu.arm_pin),
        "UARC_ARM_LEVEL": str(int(mcu.arm_level == "high")),
        "UARC_LAUNCH": pin(mcu.launch_pin),
        "UARC_LAUNCH_LEVEL": str(int(mcu.launch_level == "high")),
        "UARC_NOSE": mcu.nose_axis,
        "UARC_GPS": pin(mcu.gps_serial),
        "UARC_GPS_MODEL": mcu.gps_model,
        "UARC_GPS_BAUD": str(mcu.gps_baud),
        "UARC_GPS_TIME": str(int(launch.timestamp()) - WARMUP // RATE),
        "UARC_LORA": pin(mcu.lora_serial),
        "UARC_LORA_MODEL": mcu.lora_model,
        "UARC_LORA_BAUD": str(mcu.lora_baud),
        "UARC_LORA_M0": pin(mcu.lora_m0_pin),
        "UARC_LORA_M1": pin(mcu.lora_m1_pin),
        "UARC_LORA_AUX": pin(mcu.lora_aux_pin),
    }
    size = REPLY.size + CRC.size
    with _native(exe, hello, size=size, settings=settings) as exchange:
        yield Bench(source_id, exchange, "native", offline=True)


class SketchError(RuntimeError):
    """The sketch stopped answering. The message is for the user."""


class SketchLoop(ControlLoop):
    """Drive a sketch. Its only visible decision is the voltage on a deploy pin."""

    warmup = WARMUP
    modules = dict.fromkeys(MODULES, 0)

    def __init__(self, bench, armed, environment):
        super().__init__(bench, realtime=False, armed=armed)
        self.place = environment.latitude, environment.longitude
        self.motion = (0.0, 0.0, environment.elevation, 0.0, 0.0, 0.0)
        self.fix_after = 0

    def on_tick(self, t, state, sensors, env):
        self.motion = tuple(map(float, state[:6]))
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
        fix, position = self._position(seq, sample[1:4])
        flags, sample, _, _ = self._input(sample)
        packet = REQUEST.pack(0x31435255, seq, flags | fix, *sample, *position)
        packet += CRC.pack(zlib.crc32(packet))
        try:
            data = self.bench.exchange(packet)
        except TimeoutError as error:
            raise SketchError(
                "코드가 2초 넘게 응답하지 않았습니다. delay()나 센서 읽기가 없는 무한 반복이 있는지 확인하세요."
            ) from error
        except OSError:
            data = b""
        if len(data) != REPLY.size + CRC.size:
            raise SketchError(
                "코드가 실행 중에 멈췄습니다. 배열 범위와 포인터를 확인하세요."
            )
        reply = REPLY.unpack_from(data)
        magic, received, active, fired, count, first = reply[:6]
        loops, reads, nacks, address = reply[6:10]
        self.modules = dict(zip(MODULES, reply[10:], strict=True))
        if (
            magic != 0x31534255
            or received != seq
            or CRC.unpack_from(data, REPLY.size)[0] != zlib.crc32(data[: REPLY.size])
        ):
            raise RuntimeError(f"Unexpected sketch reply at tick {seq}.")
        time_s = (seq - self.warmup) / RATE
        if first != NOT_FIRED and self.command_time is None:
            self.command_time = time_s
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
                "active_pins": active,
                "fired_pins": fired,
                "commands": count,
                "loops": loops,
                "bus_reads": reads,
                "bus_nacks": nacks,
                "nack_address": address,
            }
        )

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
        return {
            "flight": summary,
            "command_time_s": self.command_time,
            "offset_s": offset,
        }


def wait_on_pad(config, loop: SketchLoop, seconds: int) -> dict:
    """Armed on the pad with sensor noise, and no launch."""
    _, environment = build_simulation(config)
    ticks = seconds * RATE
    loop.warmup = ticks + 1
    for sample in ground_samples(config.flight.sensors, environment, ticks):
        loop._exchange(tuple(sample), 0.0, 0.0)
    return {"flight": None, "command_time_s": loop.command_time, "offset_s": None}


def cases(mcu: McuSettings):
    """Name, armed, and the fault or pad time of every sketch test."""
    yield "nominal", True, None
    yield "pad", True, None
    if mcu.arm_pin is not None:
        yield "unarmed", False, None
    yield "imu_gap", True, "imu_gap"
    yield "baro_gap", True, "baro_gap"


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
    with connect_sketch(build, source_id, mcu, log, launch) as bench:
        loop = SketchLoop(bench, armed, config.environment)
        if fault:
            loop.transform = fault_transform(fault)
        run = partial(wait_on_pad, seconds=60) if name == "pad" else verify_flight
        result = run(config, loop)
    return {**result, "modules": loop.modules}, loop.rows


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
    if mcu.lora_serial is not None and not modules["lora_packets"]:
        issues.append(
            "lora_not_started"
            if not modules["lora_baud"]
            else "lora_baud"
            if modules["lora_garbled"]
            else "lora_asleep"
            if modules["lora_asleep"]
            else "lora_not_sent"
        )
    return issues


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
    if mcu.lora_serial is not None:
        lines.append(
            f"무선으로 {modules['lora_bytes']}바이트를 {modules['lora_packets']}번에 나눠 보냄"
        )
        if modules["lora_lost"]:
            lines.append(
                f"무선 전송 속도보다 많이 보내 {modules['lora_lost']}바이트를 잃음"
            )
    return lines


def judge(name: str, result: dict, rows: list[dict], mcu: McuSettings) -> list[str]:
    """Return the unmet checks of one case, as keys of labels.ISSUES."""
    fired = result["command_time_s"]
    issues = []
    if not rows[-1]["bus_reads"]:
        issues.append("no_sensor_read")
    if name == "nominal":
        issues += judge_modules(result["modules"], mcu)
    if name in ("pad", "unarmed"):
        return [*issues, *(["fired_when_safe"] if fired is not None else [])]
    if fired is None:
        return [*issues, "not_fired"]
    if fired < 0:
        return [*issues, "fired_before_launch"]
    if not result["flight"]["landed"]:
        issues.append("flight_incomplete")
    offset = result["offset_s"]
    if offset is None or not mcu.earliest_s <= offset <= mcu.latest_s:
        issues.append("apogee_window")
    return issues
