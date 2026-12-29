"""Stage trusted ESP32S3_FLIGHT_SINGLE sources for an isolated bench build.

Only the explicit build command compiles code. Designs never supply paths to
firmware, compilers or executables. This script has no upload step.
"""

import argparse
import difflib
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from app.avionics.boards import BOARDS, DEFAULT_BOARD, PERIOD_US, USB_PROTOCOL
from app.avionics.candidate import candidate_source
from app.avionics.toolchain import NO_WINDOW, compile_native, tool_environment
from app.config import bundled_file

HARNESS = bundled_file("backend/bench/esp32s3/src/main.cpp").parents[1]
HEADERS = [
    "app_config",
    "app_state",
    "crc32",
    "deploy",
    "flight_runtime",
    "flight_types",
    "mc06_pwm",
    "mission_commands",
    "persistent_store",
    "pin_map",
    "sd_logger",
    "sensors",
    "state_machine",
    "status_rgb",
    "tvc",
    "vertical_ekf",
    "watchdog_health",
    "web_ui",
    "states/state_handlers",
    "states/state_io",
]
SOURCES = [
    "app_state",
    "crc32",
    "deploy",
    "flight_runtime",
    "sensors",
    "state_machine",
    "tvc",
    "vertical_ekf",
    "states/state_safe",
    "states/state_calibrating",
    "states/state_prearm",
    "states/state_armed",
    "states/state_launched",
    "states/state_boost",
    "states/state_coast",
    "states/state_decelerated",
    "states/state_deployed",
    "states/state_descent",
    "states/state_landed",
    "states/state_recovery",
]


class CompileError(RuntimeError):
    """The compiler rejected the firmware. The message is its own output."""


# Present only in firmware revisions that carry the flight guards.
GUARDS = ("include/flight_guards.h", "src/flight_guards.cpp")


def stage(firmware: Path, target: Path, *, offline=False, candidate=False) -> str:
    firmware, target = firmware.resolve(), target.resolve()
    if (
        target in (firmware, HARNESS)
        or firmware in target.parents
        or target in firmware.parents
        or HARNESS in target.parents
        or target in HARNESS.parents
        or (
            target.exists()
            and any(target.iterdir())
            and not (target / "src" / "source_id.h").is_file()
        )
    ):
        raise ValueError(
            "Choose a dedicated empty bench directory outside the source trees."
        )
    files = {f"include/{name}.h" for name in HEADERS}
    files.update(f"src/{name}.cpp" for name in SOURCES)
    if offline:
        files.update(
            {"src/mc06_pwm.cpp", "src/watchdog_health.cpp", "src/persistent_store.cpp"}
        )
    guarded = [(firmware / name).is_file() for name in GUARDS]
    if any(guarded):
        if not all(guarded):
            raise FileNotFoundError("Incomplete flight guard sources.")
        if not offline:
            raise ValueError("Guarded firmware is supported only by offline tests.")
        files.update(GUARDS)
    if candidate and not offline:
        raise ValueError("Candidates are restricted to offline tests.")
    if (
        (offline or (target / "source-audit.json").exists())
        and target.exists()
        and any(target.iterdir())
    ):
        raise ValueError("Use an empty directory for each offline build.")
    for name in files:
        if not (firmware / name).is_file():
            raise FileNotFoundError(f"Missing firmware file: {name}")
    if offline and not (firmware / "platformio.ini").is_file():
        raise FileNotFoundError("Missing firmware file: platformio.ini")
    target.mkdir(parents=True, exist_ok=True)
    for folder in ("src", "shim"):
        shutil.copytree(HARNESS / folder, target / folder, dirs_exist_ok=True)
    if not offline:
        for file in ("platformio.ini", "includes.py"):
            shutil.copyfile(HARNESS / file, target / file)
    digest = hashlib.sha256()
    original = hashlib.sha256()
    changes = []
    for name in sorted(files):
        source = firmware / name
        dest = target / "flight" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        original.update(name.encode() + b"\0" + data + b"\0")
        if candidate:
            before = data.decode("utf-8").replace("\r\n", "\n")
            after = candidate_source(name, before)
            if after != before:
                changes.extend(
                    difflib.unified_diff(
                        before.splitlines(True),
                        after.splitlines(True),
                        "a/" + name,
                        "b/" + name,
                    )
                )
                data = after.encode("utf-8")
        dest.write_bytes(data)
        digest.update(name.encode() + b"\0" + data + b"\0")
    if candidate:
        name = "include/pc_guards.h"
        data = (HARNESS.parent / "offline/pc_guards.h").read_bytes()
        (target / "flight" / name).write_bytes(data)
        digest.update(name.encode() + b"\0" + data + b"\0")
        changes.extend(
            difflib.unified_diff(
                [], data.decode("utf-8").splitlines(True), "/dev/null", "b/" + name
            )
        )
    source_id = digest.hexdigest()
    if offline:
        if candidate:
            (target / "candidate.diff").write_text(
                "".join(changes), encoding="utf-8", newline="\n"
            )
        ini = (firmware / "platformio.ini").read_text(encoding="utf-8")
        header = (firmware / "include/app_config.h").read_text(encoding="utf-8")
        # Report the source configuration separately from the isolated executable.
        physical = re.findall(
            r"^\s*-DFLIGHT_PHYSICAL_DEPLOY_OUTPUT=([01])\s*$", ini, re.M
        )
        injection = re.findall(
            r"^constexpr bool kEnableBenchInjection = "
            r"(true|false|!kPhysicalDeployOutputEnabled);",
            header,
            re.M,
        )
        if physical == ["1"] and injection == ["!kPhysicalDeployOutputEnabled"]:
            injection = ["false"]
        audit = {
            "original_source_id": original.hexdigest(),
            "source_files": len(files),
            "flight_guards": all(guarded),
            "original_build_options": ini.splitlines(),
            "physical_output": physical == ["1"] if len(physical) == 1 else None,
            "test_input": injection == ["true"] if len(injection) == 1 else None,
        }
        (target / "source-audit.json").write_text(
            json.dumps(audit, indent=2), encoding="utf-8"
        )
    guard = '#ifndef UARC_OFFLINE\n#error "PC-only build"\n#endif\n' if offline else ""
    (target / "src" / "source_id.h").write_text(
        guard + f'#define UARC_SOURCE_ID "{source_id}"\n', encoding="ascii"
    )
    return source_id


def check_config(target, compiler):
    """Evaluate both preprocessor branches without compiling any output driver."""
    source = """
#include <algorithm>
#include "protocol.h"
#define UARC_ISOLATED_CORE 1
#define FLIGHT_ARM_PIN 41
#define FLIGHT_LAUNCH_WIRE_PIN 42
#include "app_config.h"
static_assert(kPhysicalDeployOutputEnabled == bool(FLIGHT_PHYSICAL_DEPLOY_OUTPUT));
static_assert(!kPhysicalDeployOutputEnabled || !kEnableBenchInjection, "UARC_TEST_INPUT_OVERLAP");
"""
    result = {}
    for physical in (0, 1):
        test = subprocess.run(
            [
                compiler,
                "-std=c++17",
                "-fsyntax-only",
                "-x",
                "c++",
                "-Ishim",
                "-Isrc",
                "-Iflight/include",
                f"-DFLIGHT_PHYSICAL_DEPLOY_OUTPUT={physical}",
                "-",
            ],
            cwd=target,
            input=source,
            text=True,
            capture_output=True,
            timeout=30,
            env=tool_environment(compiler),
            creationflags=NO_WINDOW,
        )
        if test.returncode and "UARC_TEST_INPUT_OVERLAP" not in test.stderr:
            raise RuntimeError(test.stderr)
        result["output_on" if physical else "output_off"] = test.returncode == 0
    return result


def build_image(
    pio: str, target: Path, key: str, source_id: str
) -> dict[str, str | int]:
    """Only publish a board image after verifying the compiled USB identity."""
    board = BOARDS[key]
    subprocess.run(
        [pio, "run", "-e", board.environment], cwd=target, check=True, timeout=600
    )
    build = target / ".pio" / "build" / board.environment
    elf = build / "firmware.elf"
    if board.hello(source_id) not in elf.read_bytes():
        raise RuntimeError(f"{board.label} compiled with an unexpected USB identity.")
    data = (build / f"firmware.{board.image_suffix}").read_bytes()
    if not data:
        raise RuntimeError(f"Empty {board.label} image.")
    image = target / "images" / f"uarc-bench-{key}.{board.image_suffix}"
    image.parent.mkdir(exist_ok=True)
    image.write_bytes(data)
    print(f"{board.label} · {image}", flush=True)
    return {
        "board": board.pio_id,
        "path": image.relative_to(target).as_posix(),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def virtual_driver_build(
    target: Path, directory: Path | None
) -> tuple[list[str], dict]:
    """Always compile a fresh copy of the locked archives, never loose files."""
    from app.avionics.firmware_sensors import EDITS, MOTION, PRESSURE, adapt_sensors
    from app.avionics.libraries import DRIVERS, LibraryStore
    from app.avionics.library_archive import unpack

    store = LibraryStore(directory)
    shutil.copytree(HARNESS.parent / "virtual", target / "virtual")
    shutil.copyfile(
        HARNESS.parent / "drivers/FlightSensors.h", target / "virtual/FlightSensors.h"
    )
    selection = ["static bool selectFlightSensors() {"]
    for env, field, addr, group, models in (
        ("UARC_IMU", "motion", "imuAddress", "Motion", MOTION),
        ("UARC_BARO", "barometer", "baroAddress", "Pressure", PRESSURE),
    ):
        selection.append(f'  if (const char *model = std::getenv("{env}")) {{')
        for key, (item, address) in models.items():
            selection.append(
                f'    if (!std::strcmp(model, "{key}")) {{ flightBus.{field}=uarc::{group}::{item}; flightBus.{addr}={address}; }} else'
            )
        selection.append("    return false;\n  }")
    selection.append("  return true;\n}\n")
    (target / "virtual/flight_selection.h").write_text(
        "\n".join(selection), encoding="utf-8"
    )
    source = target / "flight/src/sensors.cpp"
    if source.exists():
        (target / "virtual/flight_sensors.inc").write_text(
            adapt_sensors(source.read_text(encoding="utf-8")), encoding="utf-8"
        )
    flags = ["-DUARC_VIRTUAL_DRIVERS=1", "-Ivirtual", "-include", "Arduino.h"]
    for release, folder in zip(DRIVERS, ("mpu", "bmp", "bus", "sensor"), strict=True):
        path = target / "drivers" / folder
        path.parent.mkdir(exist_ok=True)
        unpack(store.archive(release), path)
        includes = path / "src" if (path / "src").is_dir() else path
        flags.append("-I" + includes.relative_to(target).as_posix())
    flags.extend(
        [
            "drivers/bmp/src/Adafruit_BMP5xx.cpp",
            "drivers/bmp/src/bmp5.c",
            "drivers/bus/Adafruit_I2CDevice.cpp",
            "drivers/bus/Adafruit_SPIDevice.cpp",
            "drivers/sensor/Adafruit_Sensor.cpp",
        ]
    )
    digest = hashlib.sha256()
    digest.update(json.dumps(EDITS).encode())
    for path in sorted((target / "virtual").glob("*.h")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return flags, {
        "sensor_selection": 1,
        "hal_sha256": digest.hexdigest(),
        "libraries": [d.model_dump() for d in DRIVERS],
    }


def is_flight_tree(folder: Path) -> bool:
    return all((folder / f"include/{name}.h").is_file() for name in HEADERS) and all(
        (folder / f"src/{name}.cpp").is_file() for name in SOURCES
    )


def build_native(
    firmware: Path,
    target: Path,
    cxx: str,
    *,
    offline=False,
    candidate=False,
    virtual_drivers=False,
    library_dir: Path | None = None,
) -> dict:
    """Compile the PC executable and describe it in bench.json."""
    source_id = stage(firmware, target, offline=offline, candidate=candidate)
    exe = "uarc-bench.exe" if sys.platform == "win32" else "uarc-bench"
    flags, drivers = (
        virtual_driver_build(target, library_dir) if virtual_drivers else ([], None)
    )
    built = compile_native(
        [
            cxx,
            "-std=c++17",
            "-O2",
            *(["-DUARC_OFFLINE=1"] if offline else []),
            *flags,
            "-Ishim",
            "-Iflight/include",
            "-Iflight/src",
            "src/main.cpp",
            "src/flight_core.cpp",
            "-o",
            exe,
            *(["-static"] if sys.platform == "win32" else []),
        ],
        target,
    )
    if built.returncode:
        raise CompileError(built.stderr)
    manifest = {
        "source_id": source_id,
        "period_us": PERIOD_US,
        "usb_protocol": USB_PROTOCOL,
        "images": {},
    }
    if offline:
        manifest.pop("usb_protocol")
        if drivers:
            manifest["virtual_drivers"] = drivers
        manifest.update(
            offline_protocol=1,
            variant="candidate" if candidate else "original",
            physical_outputs=False,
            native_sha256=hashlib.sha256((target / exe).read_bytes()).hexdigest(),
            config_isolation=check_config(target, cxx),
            compiler=compile_native([cxx, "--version"], target).stdout.splitlines()[0],
            audit=json.loads(
                (target / "source-audit.json").read_text(encoding="utf-8")
            ),
        )
    save_manifest(target, manifest)
    return manifest


def save_manifest(target: Path, manifest: dict) -> None:
    (target / "bench.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "firmware", type=Path, help="Trusted ESP32S3_FLIGHT_SINGLE tree"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="Dedicated build folder"
    )
    parser.add_argument("--cxx", default="g++")
    parser.add_argument(
        "--virtual-drivers",
        action="store_true",
        help="Read the design's sensor pair through virtual I2C in the flight firmware",
    )
    parser.add_argument(
        "--library-dir", type=Path, help="UARC library store for --virtual-drivers"
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="PC-only fault injection, persistence and diagnostics",
    )
    parser.add_argument(
        "--candidate",
        action="store_true",
        help="Evaluate experimental corrections in a private offline copy",
    )
    parser.add_argument(
        "--pio", help="PlatformIO executable (defaults to pio with --board)"
    )
    parser.add_argument(
        "--board",
        action="append",
        choices=[*BOARDS, "all"],
        help="Compile an isolated USB image. Repeat for multiple targets or select all.",
    )
    args = parser.parse_args()
    if (args.offline and (args.board or args.pio)) or (
        (args.candidate or args.virtual_drivers) and not args.offline
    ):
        parser.error(
            "Use --offline [--candidate] [--virtual-drivers] without --board or --pio."
        )
    if args.library_dir and not args.virtual_drivers:
        parser.error("--library-dir requires --virtual-drivers.")
    if args.virtual_drivers:
        from app.avionics.libraries import DRIVERS, LibraryStore

        try:
            store = LibraryStore(args.library_dir)
            for driver in DRIVERS:
                store.archive(driver)
        except (OSError, ValueError) as exc:
            parser.error(f"{exc} Check --library-dir or run uarc --libraries drivers.")
    selected = args.board or ([DEFAULT_BOARD] if args.pio else [])
    targets = list(BOARDS) if "all" in selected else list(dict.fromkeys(selected))
    pio = shutil.which(args.pio or "pio") if targets else None
    if targets and not pio:
        parser.error("PlatformIO is required for USB images. Pass --pio with its path.")
    target = args.output.resolve()
    try:
        manifest = build_native(
            args.firmware.resolve(),
            target,
            args.cxx,
            offline=args.offline,
            candidate=args.candidate,
            virtual_drivers=args.virtual_drivers,
            library_dir=args.library_dir,
        )
    except CompileError as exc:
        parser.exit(1, f"{exc}\n")
    source_id = manifest["source_id"]
    print(f"Native bench {target}\nFlight sources {source_id}", flush=True)
    if pio:
        for key in targets:
            manifest["images"][key] = build_image(pio, target, key, source_id)
            save_manifest(target, manifest)


if __name__ == "__main__":
    main()
