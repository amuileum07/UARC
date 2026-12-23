"""Run all supported IMU/barometer pairs in an isolated native firmware build."""

import argparse
import json
from itertools import product
from pathlib import Path

from app.avionics.firmware_sensors import MOTION, PRESSURE
from app.avionics.offline import Criteria, load_design, run_flight, write_json
from app.schemas import SensorSuite
from app.sensor_presets import sensor_preset


def check(folder: Path, design: Path, criteria_file: Path, output: Path) -> bool:
    meta = json.loads((folder / "bench.json").read_bytes())
    if not meta.get("virtual_drivers", {}).get("sensor_selection"):
        raise ValueError("Use a current --offline --virtual-drivers build.")
    criteria = Criteria.model_validate_json(criteria_file.read_bytes())
    original, config = load_design(design, None)
    original_sensors = original.flight.sensors
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for motion, pressure in product(MOTION, PRESSURE):
        sensors = {}
        for kind in ("barometer", "accelerometer", "gyroscope"):
            preset = sensor_preset(kind, pressure if kind == "barometer" else motion)
            sensors[kind] = preset.settings.model_copy(
                update={"position_m": getattr(original_sensors, kind).position_m}
            )
        suite = SensorSuite(seed=original_sensors.seed, **sensors)
        cfg = config.model_copy(deep=True)
        variant = original.model_copy(deep=True)
        variant.flight.sensors = cfg.flight.sensors = suite
        dest = output / f"{motion}_{pressure}"
        dest.mkdir()
        try:
            record, rows = run_flight(folder, (variant, cfg), criteria, "nominal", dest)
            failures = [name for name, value in record["checks"].items() if not value]
            first = next(
                (r["time_s"] for r in rows if r["state_name"] == "LANDED"), None
            )
            row = {
                "end_state": record["end_state"],
                "ticks": len(rows),
                "impact_s": record["diagnostics"]["touchdown_s"],
                "landed_s": first,
                "failed": failures,
                "offset_s": record["offset_s"],
            }
        except (RuntimeError, ArithmeticError, ValueError) as exc:
            row = {"failed": ["execution"], "error": str(exc)}
        results.append({"motion": motion, "pressure": pressure, **row})
        print(motion, pressure, row["failed"] or "OK", flush=True)
    passed = sum(not r["failed"] for r in results)
    write_json(
        output / "matrix.json",
        {
            "passed": passed,
            "total": len(results),
            "mode": "lockstep",
            "physical_outputs": False,
            "build": meta["native_sha256"],
            "seed": original_sensors.seed,
            "cases": results,
        },
    )
    return passed == len(results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    for key in ("bench", "criteria", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        if not check(args.bench, args.design, args.criteria, args.output):
            parser.exit(2, "Unmet sensor matrix criteria. Inspect matrix.json.\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
