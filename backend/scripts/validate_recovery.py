"""Offline recovery benchmark. Run from backend with a RocketPy source checkout."""

import argparse
import hashlib
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import cos, hypot, radians, sin
from pathlib import Path

import numpy as np

from app.schemas import SimulationConfig
from app.simulation.engine import build_environment
from app.simulation.monte_carlo import run_monte_carlo
from app.simulation.recovery import (
    MEMORY_M,
    MEMORY_S,
    UPDATE_GATES_M,
    WINDOW_S,
    _at,
    _clean,
    _steady,
    assess_recovery,
    score_updates,
    update_descent,
)
from scripts.validate_team_flights import (
    ASSUMED,
    FLIGHTS,
    SPREAD,
    configuration,
    recovery_model,
    recovery_track,
)

DOCUMENTS = Path(__file__).resolve().parents[2] / "docs" / "validation"
SOUNDING = DOCUMENTS / "kepz_20220624_12z.csv"
NAMES = ("Genesis", "Prometheus", "Halcyon", "Juno III")
MC = {
    **SPREAD,
    "seed": 1,
    "wind_transition_m": 1000.0,
    "upper_wind_std_m_s": 2.0,
    "independent_parachutes": True,
}


def wind(direction: float, speed_knots: float) -> tuple[float, float]:
    speed = speed_knots * 1852 / 3600
    return -sin(radians(direction)) * speed, -cos(radians(direction)) * speed


def prometheus(config: SimulationConfig, *, local: bool) -> SimulationConfig:
    """Use only weather observations before launch. Replace the fitted temperature."""
    rows = np.genfromtxt(SOUNDING, delimiter=",", skip_header=1)
    air = config.model_dump(mode="json")
    vectors = [(z, *wind(d, s)) for z, _, _, d, s in rows if np.isfinite([d, s]).all()]
    air["environment"].update(
        pressure=[[z, p * 100] for z, p, _, _, _ in rows],
        temperature=[[z, t + 273.15] for z, _, t, _, _ in rows if np.isfinite(t)],
        wind_u=[[z, e] for z, e, _ in vectors],
        wind_v=[[z, n] for z, _, n in vectors],
    )
    if local:
        # Iowa Environmental Mesonet, KTCS, 14:55 UTC, 190 degrees at 2 knots.
        # A distant proxy (~47 km), not a measurement at Spaceport America.
        e, n = wind(190, 2)
        air["environment"]["pad_wind"] = {
            "east_m_s": e,
            "north_m_s": n,
            "blend_height_m": 200.0,
        }
    return SimulationConfig.model_validate_json(json.dumps(air))


def batch(config: SimulationConfig, count: int):
    payload = config.model_dump(mode="json")
    if config.environment.atmosphere_type == "reanalysis":
        # Freeze the hourly profile. The deterministic score keeps its native grid.
        env = build_environment(config.environment)
        heights = np.arange(env.elevation, env.elevation + 6001, 50.0)
        payload["environment"].update(
            atmosphere_type="custom_atmosphere",
            atmosphere_file=None,
            atmosphere_dictionary=None,
        )
        for key, source in (
            ("pressure", env.pressure),
            ("temperature", env.temperature),
            ("wind_u", env.wind_velocity_x),
            ("wind_v", env.wind_velocity_y),
        ):
            payload["environment"][key] = [[z, float(source(z))] for z in heights]
    payload["flight"]["monte_carlo"] = {**MC, "samples": count}
    cfg = SimulationConfig.model_validate_json(json.dumps(payload))
    return run_monte_carlo(cfg, progress=lambda *_: None).landing_region


def score_region(config: SimulationConfig, trials: int, target: tuple[float, float]):
    region = batch(config, trials)
    if region is None:
        raise ValueError("Fewer than two paired simulated impacts.")
    distance = hypot(*(np.array(target) - region.center_m))
    return {
        **region.model_dump(mode="json"),
        "observed_distance_from_center_m": distance,
        "inside": {
            str(p): distance <= getattr(region, f"radius{p}_m") for p in (50, 90, 95)
        },
    }


def check_other_heights(model, track, report):
    """Sensitivity check on the same traces, never additional independent flights."""
    if report.target_xy_m is None:
        return []
    heights = _steady(np.asarray(track.heights))
    peak = heights[np.argmax(heights[:, 1]), 0]
    fixes, _, _ = _clean(track, heights, peak)
    height = (
        model.path[0, 0] if report.landing_error_m is not None else report.last_height_m
    )
    scores = score_updates(
        model,
        fixes,
        peak,
        np.array(report.target_xy_m),
        height,
        gates=tuple(range(int(max(UPDATE_GATES_M)), 0, -100)),
    )
    rows = []
    for u in scores:
        row = {
            "gate_m": u.gate_m,
            "observed_height_m": u.observed_height_m,
            "reset_m": reset_error(u.model_dump()),
            "updated_m": u.updated_error_m,
            "post_open_drift": u.stage_reset_error_m is not None,
        }
        # Also report short-range regressions that a landing score can obscure.
        i = np.searchsorted(fixes[:, 0], u.observation_s)
        passed = np.flatnonzero(fixes[i:, 1] <= u.observed_height_m - 100)
        if len(passed):
            _, h, x, y = fixes[i + passed[0]]
            if h >= height and u.observed_height_m - h <= 115:
                forecast = update_descent(model, fixes[: i + 1])
                original = forecast.reset_path
                if original is None:
                    original = forecast.path
                row.update(
                    next_height_m=h,
                    next_reset_m=hypot(*(_at(original, h) - [x, y])),
                    next_updated_m=hypot(*(_at(forecast.path, h) - [x, y])),
                )
        rows.append(row)
    return rows


def reset_error(update):
    return (
        update["updated_error_m"]
        if update["stage_reset_error_m"] is None
        else update["stage_reset_error_m"]
    )


def audit_recovery(name: str, *, data: Path, trials: int):
    warnings.filterwarnings("ignore")
    case = FLIGHTS[name]
    cfg = configuration(case, data, ("transonic_v1", ASSUMED["nominal"]), descend=True)
    track = recovery_track(name, data)
    sources = {
        case["record"][0]: data / "rockets" / case["record"][0],
        case["gnss"][0]: data / "rockets" / case["gnss"][0],
    }
    if name == "Prometheus":
        cfg = prometheus(cfg, local=False)
        sources[SOUNDING.name] = SOUNDING
    else:
        sources[case["weather"]] = data / "weather" / case["weather"]
    reference = cfg
    model = recovery_model(reference, track)
    before = assess_recovery(track, model)
    after = before
    if name == "Prometheus":
        cfg = prometheus(cfg, local=True)
        after = assess_recovery(track, recovery_model(cfg, track))
    item = {
        "rocket": name,
        "sha256": {
            key: hashlib.sha256(path.read_bytes()).hexdigest()
            for key, path in sources.items()
        },
        "weather": "KEPZ 12 UTC + KTCS 14:55 UTC proxy"
        if name == "Prometheus"
        else "ERA5 reanalysis, no pad observation",
        "before_pad_blend_error_m": before.landing_error_m,
        "gate_sweep_without_surface_proxy": check_other_heights(model, track, before),
        **after.model_dump(mode="json"),
    }
    if name == "Prometheus":
        item["without_surface_proxy"] = before.model_dump(
            mode="json", include={"landing_error_m", "updates", "predicted_xy_m"}
        )
    if trials and after.landing_error_m is not None:
        item["landing_region"] = score_region(cfg, trials, after.target_xy_m)
        if name == "Prometheus":
            item["without_surface_proxy"]["landing_region"] = score_region(
                reference, trials, before.target_xy_m
            )
    return item


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    if isinstance(value, float):
        return round(value, 4)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rocketpy", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=60)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.trials != 0 and not 2 <= args.trials <= 500:
        parser.error("Use 0 or 2–500 trials.")
    with ProcessPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                partial(
                    audit_recovery,
                    data=args.rocketpy.resolve() / "data",
                    trials=args.trials,
                ),
                NAMES,
            )
        )
    scored = [r["landing_region"] for r in rows if "landing_region" in r]
    no_proxy = [
        r.get("without_surface_proxy", r)["landing_region"]
        for r in rows
        if "landing_region" in r
    ]
    paired = [r for r in rows if r["landing_error_m"] is not None]
    comparisons = []
    for gate in UPDATE_GATES_M:
        for use_proxy in (False, True):
            selected = [
                (row, u)
                for row in paired
                for u in (row if use_proxy else row.get("without_surface_proxy", row))[
                    "updates"
                ]
                if u["gate_m"] == gate
            ]
            if not selected:
                continue
            scores = [u for _, u in selected]
            nominal, anchored, updated = [
                float(np.mean([u[k] for u in scores]))
                for k in (
                    "baseline_error_m",
                    "position_only_error_m",
                    "updated_error_m",
                )
            ]
            reset = float(np.mean([reset_error(u) for u in scores]))
            stationary = float(
                np.mean(
                    [
                        hypot(*(np.array(row["target_xy_m"]) - u["observed_xy_m"]))
                        for row, u in selected
                    ]
                )
            )
            comparisons.append(
                {
                    "gate_m": gate,
                    "ktcs_proxy": use_proxy,
                    "n": len(scores),
                    "mean_baseline_m": nominal,
                    "mean_position_only_m": anchored,
                    "mean_stationary_m": stationary,
                    "mean_stage_reset_m": reset,
                    "mean_updated_m": updated,
                    "reduction_vs_stage_reset_percent": 100 * (1 - updated / reset)
                    if reset
                    else None,
                    "reduction_percent": 100 * (1 - updated / nominal)
                    if nominal
                    else None,
                }
            )
    report = {
        "update_gates_m": UPDATE_GATES_M,
        "drift_window_s": WINDOW_S,
        "memory_s": MEMORY_S,
        "memory_m": MEMORY_M,
        "paired_replay": comparisons,
        "monte_carlo": {**MC, "samples": args.trials},
        "inferred_landings": sum(r["landing_error_m"] is not None for r in rows),
        "regions_scored": len(scored),
        "included_without_surface_proxy": {
            str(p): sum(region["inside"][str(p)] for region in no_proxy)
            for p in (50, 90, 95)
        },
        "included": {
            str(p): sum(region["inside"][str(p)] for region in scored)
            for p in (50, 90, 95)
        },
        "flights": rows,
    }
    for row in rows:
        print(
            row["rocket"],
            row["status"],
            "prelaunch",
            row["before_pad_blend_error_m"],
            row["landing_error_m"],
            "at height",
            row["same_height_error_m"],
            "replay",
            [(u["gate_m"], u["updated_error_m"]) for u in row["updates"]],
        )
    if args.output:
        args.output.write_text(
            json.dumps(rounded(report), indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
