"""Run the original and an optional candidate on a PC. No serial or RF access."""

import argparse
import csv
import json
import platform
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from app.cli import read_payload
from app.design import compile_design
from app.design_files import validate_design_file
from app.radio.session import samples, simulate
from app.schemas import MonteCarloConfig, RocketDesign, SensorSuite
from app.schemas.radio import RADIO_SETTINGS
from app.simulation.monte_carlo import sample_inputs

from .assessment import FAULTS, GUARD_FAULTS, Criteria, assess, fault_transform
from .firmware_sensors import SensorPair
from .flight import (
    ACCEL_LIMIT_G,
    ACCEL_LIMITS_G,
    WARMUP,
    ControlLoop,
    check_input,
    verify_flight,
)
from .link import connect_offline
from .probes import guarded_scenarios, run_probe, scenarios
from .report import render_report


def write_json(path, obj):
    path.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def write_rows(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def load_design(source, sensors):
    design = (
        source
        if isinstance(source, RocketDesign)
        else validate_design_file(read_payload(source))
    )
    if sensors:
        design.flight.sensors = SensorSuite.model_validate_json(read_payload(sensors))
        design = validate_design_file(design.model_dump_json())
    cfg, _ = compile_design(design)
    check_input(cfg)
    return design, cfg


def radio_cases(directory, rows, circuit=None):
    results = {}
    profiles = (
        {
            path.stem: RADIO_SETTINGS.validate_json(path.read_bytes())
            for path in sorted(directory.glob("*.json"))
        }
        if directory
        else {r.kind: r for r in circuit.radios}
    )
    for identifier, settings in profiles.items():
        trace = samples(settings, rows)
        cases = {}
        for name, params in (
            ("nominal", {}),
            ("loss", {"loss_probability": 0.1}),
            ("slow", {"link_ms": settings.period_ms * 2.0}),
        ):
            run = simulate(settings.model_copy(update=params), trace)
            cases[name] = dict(Counter(row["status"] for row in run.rows))
        results[identifier] = {
            "settings": settings.model_dump(),
            "samples": len(trace),
            "results": cases,
        }
    if not results:
        raise ValueError("No radio profiles found.")
    return results


def phase_errors(rows, time):
    sections = {}
    for label, part in (
        ("before", [r for r in rows if r["time_s"] < time]),
        ("after", [r for r in rows if r["time_s"] >= time]),
    ):
        if not part:
            continue
        sections[label] = {
            "height_rmse_m": float(
                np.sqrt(
                    np.mean(
                        [(r["ekf_height_m"] - r["height_agl_m"]) ** 2 for r in part]
                    )
                )
            ),
            "velocity_rmse_m_s": float(
                np.sqrt(
                    np.mean([(r["ekf_velocity_m_s"] - r["vz_m_s"]) ** 2 for r in part])
                )
            ),
        }
    return sections


def run_flight(
    folder,
    design_cfg,
    criteria,
    name,
    dest,
    *,
    fault=None,
    draw=None,
    pace=False,
    radios=None,
):
    design, config = design_cfg
    manifest = json.loads((folder / "bench.json").read_bytes())
    pair = (
        SensorPair.from_suite(config.flight.sensors)
        if manifest.get("virtual_drivers")
        else None
    )
    if draw:
        config = config.model_copy(deep=True)
        design = design.model_copy(deep=True)
        design.flight.sensors.seed = config.flight.sensors.seed = draw.recovery_seed
    rng = np.random.get_state()
    try:
        np.random.seed(config.flight.sensors.seed)
        with (
            TemporaryDirectory() as tmp,
            connect_offline(
                folder, Path(tmp) / "checkpoint", paced=pace, pair=pair
            ) as bench,
        ):
            loop = ControlLoop(bench, pace, name != "unarmed")
            if pair:
                loop.accel_limit_g = ACCEL_LIMITS_G.get(pair.motion, ACCEL_LIMIT_G)
            if fault:
                loop.transform = fault_transform(fault)
            result = verify_flight(config, loop, draw=draw)
    finally:
        np.random.set_state(rng)
    rows = loop.rows
    guards = bool(manifest["audit"].get("flight_guards"))
    record = assess(result, rows, criteria, fault=fault, guards=guards)
    record.update(
        flight_sensors=vars(pair) if pair else None,
        name=name,
        kind="monte_carlo" if draw else "fault" if fault else "flight",
        fault=fault,
        draw=draw.model_dump() if draw else None,
        seed=config.flight.sensors.seed,
        apogee_m=result["flight"]["apogee_agl_m"],
    )
    if result["command_time_s"] is not None:
        end = len(rows) - result["diagnostics"]["post_impact_ticks"]
        record["phase_errors"] = phase_errors(
            rows[WARMUP:end], result["command_time_s"]
        )
    if (radios or (design.circuit and design.circuit.radios)) and name == "nominal":
        record["radio"] = radio_cases(radios, rows, design.circuit)
        record["checks"]["radio_nominal"] = all(
            entry["results"]["nominal"].get("simulated_rx", 0) == entry["samples"]
            for entry in record["radio"].values()
        )
    # The basic verdict does not include the independent acceptance requirements.
    result["basic_passed"] = result["passed"]
    result["passed"] = all(record["checks"].values())
    result["assessment"] = record
    result["criteria"] = criteria.model_dump()
    result["variant"] = manifest["variant"]
    write_json(dest / "report.json", result)
    (dest / "design.uarc").write_text(
        design.model_dump_json(indent=2), encoding="utf-8"
    )
    (dest / "report.html").write_text(render_report(result, rows), encoding="utf-8")
    return record, rows


def run_suite(args, progress=lambda name: None):
    criteria = Criteria.model_validate_json(args.criteria.read_bytes())
    inputs = load_design(args.design, args.sensors)
    short = load_design(args.short_design, args.sensors) if args.short_design else None
    settings = (
        MonteCarloConfig.model_validate_json(args.monte_carlo.read_bytes())
        if args.monte_carlo
        else None
    )
    folders = {"original": args.original}
    if args.candidate:
        folders["candidate"] = args.candidate
    manifests = {
        key: json.loads((folder / "bench.json").read_bytes())
        for key, folder in folders.items()
    }
    for key, m in manifests.items():
        if (
            m.get("offline_protocol") != 1
            or m["variant"] != key
            or m["audit"]["original_source_id"] != manifests["original"]["source_id"]
            or m.get("virtual_drivers") != manifests["original"].get("virtual_drivers")
        ):
            raise ValueError("Provide matched offline original and candidate builds.")
    audit = manifests["original"]["audit"]
    pair = (
        SensorPair.from_suite(inputs[1].flight.sensors)
        if manifests["original"].get("virtual_drivers")
        else None
    )
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    summary = {
        "flight_sensors": vars(pair) if pair else None,
        "physical_outputs": False,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "rocketpy": version("rocketpy"),
        "criteria": criteria.model_dump(),
        "monte_carlo": settings.model_dump() if settings else None,
        "manifests": manifests,
        "source_separation": False
        if audit["physical_output"] and audit["test_input"]
        else True
        if audit["physical_output"] is False or audit["test_input"] is False
        else None,
        "cases": [],
    }
    if args.candidate:
        (out / "candidate.diff").write_bytes(
            (args.candidate / "candidate.diff").read_bytes()
        )

    def save(variant, record, rows, dest):
        progress(record["name"])
        record.update(variant=variant, passed=all(record["checks"].values()))
        write_rows(dest / "control.csv", rows)
        write_json(dest / "assessment.json", record)
        summary["cases"].append(record)
        write_json(out / "summary.json", summary)
        print(
            variant,
            record["name"],
            "OK" if record["passed"] else "FAIL",
            " ".join(k for k, v in record["checks"].items() if not v),
            flush=True,
        )

    for key, folder in folders.items():
        guarded = manifests[key]["audit"].get("flight_guards")
        for case in guarded_scenarios() if guarded else scenarios():
            dest = out / key / case.name
            dest.mkdir(parents=True)
            save(key, *run_probe(folder, case, pair=pair), dest)
        for index, path in enumerate(args.replay, 1):
            from .replay import replay

            name = f"replay_{index:02d}"
            dest = out / key / name
            dest.mkdir(parents=True)
            record, rows = replay(folder, path, name, pair=pair)
            save(key, record, rows, dest)
    flights = [("nominal", inputs, None, None), ("unarmed", inputs, None, None)]
    if short:
        flights.insert(1, ("short", short, None, None))
    flights.extend((name, inputs, name, None) for name in FAULTS)
    if all(m["audit"].get("flight_guards") for m in manifests.values()):
        flights.extend((name, inputs, name, None) for name in GUARD_FAULTS)
    if settings:
        flights.extend(
            (f"trial_{draw.trial:03d}", inputs, None, draw)
            for draw in sample_inputs(settings)
        )
    for name, cfg, fault, draw in flights:
        for key, folder in folders.items():
            dest = out / key / name
            dest.mkdir(parents=True)
            try:
                record, rows = run_flight(
                    folder,
                    cfg,
                    criteria,
                    name,
                    dest,
                    fault=fault,
                    draw=draw,
                    pace=args.realtime and name in ("nominal", "short", "unarmed"),
                    radios=args.radios,
                )
            except (ArithmeticError, RuntimeError, ValueError) as exc:
                # Never drop an invalid Monte Carlo trial from the denominator.
                if not draw:
                    raise
                record = {
                    "kind": "monte_carlo",
                    "name": name,
                    "draw": draw.model_dump(),
                    "checks": {"simulation_completed": False},
                    "error": str(exc),
                }
                rows = [{"error": str(exc)}]
            save(key, record, rows, dest)
    from .comparison import finish

    return finish(out, summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    for key in (
        "original",
        "candidate",
        "short-design",
        "sensors",
        "criteria",
        "monte-carlo",
        "radios",
        "output",
    ):
        parser.add_argument(
            "--" + key, type=Path, required=key in ("original", "criteria", "output")
        )
    parser.add_argument("--replay", type=Path, action="append", default=[])
    parser.add_argument(
        "--realtime",
        action="store_true",
        help="Pace the nominal, short and inhibited runs.",
    )
    args = parser.parse_args()
    try:
        passed = run_suite(args)
    except (ValueError, RuntimeError, ArithmeticError, OSError, KeyError) as exc:
        parser.exit(1, f"Offline verification stopped: {exc}\n")
    if not passed:
        parser.exit(2, "Unmet criteria. Inspect index.html and summary.json.\n")


if __name__ == "__main__":
    main()
