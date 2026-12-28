"""Check drag and thrust multipliers fitted to recorded climbs.

Uses the same published flights as validate_team_flights.py. Run from backend/:
    uv run python scripts/validate_calibration.py --rocketpy ../../RocketPy \
        --output ../docs/validation/calibration_audit.json
Conclusions: docs/VALIDATION.md.
"""

import argparse
import json
import statistics
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from app.importers.flight_record import climb_record
from app.schemas import MonteCarloDraw
from app.simulation.calibration import Climb, fit_flight, fly
from app.simulation.engine import build_simulation, run_simulation, sample_flight
from scripts.validate_team_flights import (
    ASSUMED,
    FLIGHTS,
    configuration,
    percent,
    record,
)

# The invented second flights: what stays with the rocket and what changes per flight,
# one standard deviation each.
LASTING = {"drag_percent": 15, "thrust_percent": 4, "mass_percent": 1}
CHANGING = {"thrust_percent": 3, "wind_m_s": 2, "rail_deg": 1}
ROCKETS = ("Astra", "Genesis", "NDRT 2020", "Bella Lui")


def nominal(name, data):
    return configuration(FLIGHTS[name], data, ("transonic_v1", ASSUMED["nominal"]))


def with_record(config, climb):
    return config.model_copy(
        update={"flight": config.flight.model_copy(update={"record": climb})}
    )


def fitted(name, data: Path):
    """Fit one published climb, then predict its apogee from the first 60% only."""
    warnings.filterwarnings("ignore")
    config = with_record(nominal(name, data), record(name, data))
    runs = []
    fit = fit_flight(config, progress=runs.append)
    early = fit_flight(config, until=0.6)
    values = fit.calibration
    top = fit.measured_apogee_m
    return {
        "rocket": name,
        "drag_factor": round(values.drag_factor, 3),
        "drag_std_percent": round(values.drag_std_pct, 1),
        "thrust_factor": round(values.thrust_factor, 3),
        "thrust_std_percent": round(values.thrust_std_pct, 1),
        "recorded_apogee_m": round(top),
        "error_before_percent": percent(fit.before_apogee_m, top),
        "error_after_percent": percent(fit.after_apogee_m, top),
        "rms_error_percent": round(100 * fit.rms_error_m / top, 2),
        "error_from_first_60_percent": percent(early.after_apogee_m, top),
        "simulations": max(runs),
        "notes": len(fit.notes),
    }


def transfer(case, data: Path):
    """Calibrate on one invented flight and predict the next one."""
    warnings.filterwarnings("ignore")
    config = nominal(ROCKETS[case % len(ROCKETS)], data)
    rng = np.random.default_rng((2026, case))
    lasting = rng.standard_normal(3) * [LASTING[key] / 100 for key in LASTING]

    def real_flight():
        thrust, east, north, tilt, side = rng.standard_normal(5)
        draw = MonteCarloDraw(
            trial=1,
            recovery_seed=0,
            wind_east_offset_m_s=float(east) * CHANGING["wind_m_s"],
            wind_north_offset_m_s=float(north) * CHANGING["wind_m_s"],
            mass_factor=float(np.exp(lasting[2])),
            drag_factor=float(np.exp(lasting[0])),
            thrust_factor=float(
                np.exp(lasting[1] + thrust * CHANGING["thrust_percent"] / 100)
            ),
            rail_tilt_offset_deg=float(tilt) * CHANGING["rail_deg"],
            rail_side_offset_deg=float(side) * CHANGING["rail_deg"],
        )
        rocket, environment = build_simulation(config, draw=draw)
        return Climb(
            run_simulation(rocket, environment, sample_flight(config.flight, draw))
        )

    first, second = real_flight(), real_flight()
    # A 20 Hz altimeter with 1 m resolution and a slow 0.3% drift.
    times = np.arange(first.times[0], first.apogee_time + 1, 0.05)
    drift = 1 + 0.003 * np.sin(times / 4 + rng.uniform(0, 6.3))
    heights = np.round(first.at(times) * drift + rng.normal(0, 0.5, len(times)))
    fit = fit_flight(with_record(config, climb_record(times, heights, "x", "0" * 64)))
    values = fit.calibration
    predictions = {
        "uncalibrated": fly(config, 1, 1),
        "drag_only": fly(config, values.drag_factor, 1),
        "drag_and_thrust": fly(config, values.drag_factor, values.thrust_factor),
    }
    miss = np.log(values.drag_factor) - lasting[0]
    return {
        "drag_miss_percent": 100 * float(miss),
        "inside_two_deviations": bool(abs(100 * miss) <= 2 * values.drag_std_pct),
        **{
            key: 100 * (climb.apogee / second.apogee - 1)
            for key, climb in predictions.items()
        },
    }


def scatter(values, digits=1):
    return {
        "mean": round(statistics.mean(values), digits),
        "standard_deviation": round(statistics.stdev(values), digits),
        "range": [round(min(values), digits), round(max(values), digits)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rocketpy", type=Path, required=True)
    parser.add_argument("--cases", type=int, default=60)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.rocketpy.resolve() / "data"
    with ProcessPoolExecutor(6) as pool:
        flights = pool.map(partial(fitted, data=data), FLIGHTS)
        cases = pool.map(partial(transfer, data=data), range(args.cases))
        flights, cases = list(flights), list(cases)
    report = {
        "published_flights": flights,
        "summary": {
            key: scatter([row[key] for row in flights], digits)
            for key, digits in (
                ("drag_factor", 3),
                ("thrust_factor", 3),
                ("error_before_percent", 1),
                ("error_from_first_60_percent", 1),
            )
        },
        "invented_second_flight": {
            "cases": args.cases,
            "lasting_error": LASTING,
            "error_per_flight": CHANGING,
            "drag_inside_two_deviations": sum(
                c["inside_two_deviations"] for c in cases
            ),
            **{
                key: scatter([c[key] for c in cases])
                for key in (
                    "drag_miss_percent",
                    "uncalibrated",
                    "drag_only",
                    "drag_and_thrust",
                )
            },
        },
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
