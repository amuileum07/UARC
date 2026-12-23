"""Produce an inspectable I2C sensor adapter for a clean FLIGHT_SINGLE checkout."""

import argparse
import difflib
import json
import shutil
from pathlib import Path

from app.avionics.firmware_sensors import SensorPair, adapt_sensors
from app.design_files import validate_design_file


def export(firmware: Path, design: Path, target: Path) -> SensorPair:
    cfg = validate_design_file(design.read_bytes())
    suite = cfg.flight.sensors
    if not suite or not all((suite.accelerometer, suite.gyroscope, suite.barometer)):
        raise ValueError("Select a complete IMU and pressure sensor in the design.")
    pair = SensorPair.from_suite(suite)
    if target.resolve().is_relative_to(firmware.resolve()):
        raise ValueError("Choose a new output directory outside the original firmware.")
    source = (firmware / "src/sensors.cpp").read_text(encoding="utf-8")
    converted = adapt_sensors(source, pair)
    adapter = Path(__file__).resolve().parents[1] / "bench/drivers/FlightSensors.h"
    target.mkdir(parents=True, exist_ok=False)
    (target / "include").mkdir()
    (target / "src").mkdir()
    shutil.copyfile(adapter, target / "include/FlightSensors.h")
    (target / "src/sensors.cpp").write_text(converted, encoding="utf-8")
    changes = difflib.unified_diff(
        source.splitlines(True),
        converted.splitlines(True),
        "a/src/sensors.cpp",
        "b/src/sensors.cpp",
    )
    (target / "sensors.diff").write_text("".join(changes), encoding="utf-8")
    (target / "selection.json").write_text(
        json.dumps(vars(pair), indent=2) + "\n", encoding="utf-8"
    )
    return pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("design", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        pair = export(args.firmware, args.design, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{pair.motion} + {pair.pressure} -> {args.output}")


if __name__ == "__main__":
    main()
