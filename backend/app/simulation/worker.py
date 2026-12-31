"""Spawn entry point: build, solve, and save one run without GUI imports."""

import os
import sys
import traceback
from importlib.metadata import version
from multiprocessing import parent_process
from pathlib import Path
from threading import Thread
from time import sleep

from app.native_output import capture_output as solver_output


def _watch_parent() -> None:
    parent = parent_process()
    if parent is not None:
        while parent.is_alive():
            sleep(0.5)
        # The host died; abandon partial output rather than leave an orphan solver.
        os._exit(1)


def _write_stage(directory: Path, stage: str) -> None:
    from app.storage import atomic_json

    # The Windows monitor can briefly hold progress.json open across a replace.
    for attempt in range(5):
        try:
            atomic_json(directory / "progress.json", {"stage": stage})
            return
        except PermissionError as error:
            if getattr(error, "winerror", None) not in (5, 32) or attempt == 4:
                raise
            sleep(0.01)


def run_worker(directory_name: str) -> None:
    directory = Path(directory_name)
    with solver_output(directory / "solver.log"):
        print(f"Worker started run_id={directory.name} pid={os.getpid()}")
        Thread(target=_watch_parent, name="parent-watch", daemon=True).start()
        try:
            _solve(directory)
        except Exception as error:
            from app.storage import atomic_json

            traceback.print_exc()
            atomic_json(
                directory / "error.json",
                {
                    "message": f"{type(error).__name__}: {error}"[:4096],
                    "traceback": traceback.format_exc()[-32_768:],
                },
            )
            raise SystemExit(1) from error
        print(f"Worker succeeded run_id={directory.name}")


def _solve(directory: Path) -> None:
    # Import numerical libraries only in the child, after thread limits are set.
    import numpy as np

    from app.schemas import FlightSummary, SensorSummary, SimulationConfig
    from app.schemas.simulation import INSTRUMENT_COLUMNS
    from app.simulation.calibration import fit_flight
    from app.simulation.engine import (
        build_simulation,
        flight_instruments,
        run_simulation,
        sensor_readings,
        summarize_flight,
    )
    from app.simulation.ignition import ignition_report
    from app.simulation.monte_carlo import run_monte_carlo
    from app.simulation.recovery import (
        assess_recovery,
        observed_ground,
        simulated_descent,
    )
    from app.storage import atomic_json, save_result

    atomic_json(
        directory / "runtime.json",
        {
            "python": sys.version,
            "rocketpy": version("rocketpy"),
            "numpy": version("numpy"),
            "scipy": version("scipy"),
        },
    )
    _write_stage(directory, "building")
    config = SimulationConfig.model_validate_json(
        (directory / "input.json").read_text(encoding="utf-8")
    )
    suite = config.flight.sensors
    if (
        config.flight.monte_carlo is not None
        or config.flight.record is not None
        or suite is not None
    ):
        # Keep nominal recovery noise independent of both analysis seeds.
        np.random.seed(0)
    readings = {}
    stage_tracks = None
    tether_tracks = None
    if config.stages:
        from app.simulation.engine import sensor_readings_from_arrays
        from app.simulation.multistage import run_multistage_simulation

        _write_stage(directory, "simulating")
        multi = run_multistage_simulation(config)
        summary = FlightSummary.model_validate(multi.summary)
        solution = multi.solution
        instruments = multi.instruments
        stage_tracks = [
            (st.id, st.name, order, arr) for st, order, arr in multi.stage_tracks
        ]
        tether_tracks = multi.tether_tracks
        if suite is not None:
            _write_stage(directory, "sensors")
            readings = sensor_readings_from_arrays(
                solution,
                multi.derivatives,
                multi.primary_rocket,
                multi.environment,
                suite,
            )
            summary.sensor_samples = [
                SensorSummary(
                    kind=kind,
                    sampling_rate_hz=getattr(suite, kind).sampling_rate_hz,
                    rows=len(rows),
                )
                for kind, rows in readings.items()
            ]
        del multi
    else:
        rocket, environment = build_simulation(config)
        _write_stage(directory, "simulating")
        flight = run_simulation(rocket, environment, config.flight)
        summary = FlightSummary.model_validate(summarize_flight(flight))
        instruments = flight_instruments(flight)
        pressure = instruments[:, INSTRUMENT_COLUMNS.index("dynamic_pressure_pa")]
        peak = int(np.argmax(pressure))
        summary.max_q_time_s = float(flight.solution_array[peak, 0])
        summary.max_q_pa = float(pressure[peak])
        if config.motor is not None:
            summary.burn_start_time_s = float(flight.rocket.motor.burn_start_time)
            summary.burn_end_time_s = float(flight.rocket.motor.burn_out_time)
        if config.flight.record is not None and config.flight.record.recovery:
            track = config.flight.record.recovery
            descent = simulated_descent(flight, track.reference)
            if descent is not None:
                summary.recovery = assess_recovery(
                    track, descent, ground_m=observed_ground(flight, track)
                )
        if suite is not None:
            _write_stage(directory, "sensors")
            readings = sensor_readings(flight, suite)
            summary.sensor_samples = [
                SensorSummary(
                    kind=kind,
                    sampling_rate_hz=getattr(suite, kind).sampling_rate_hz,
                    rows=len(rows),
                )
                for kind, rows in readings.items()
            ]
        solution = flight.solution_array
        del flight, rocket, environment
    if config.flight.ignition is not None:
        summary.ignition = ignition_report(config.flight.ignition)
    if config.flight.record is not None:
        summary.flight_fit = fit_flight(
            config,
            progress=lambda run: _write_stage(directory, f"Flight record {run}"),
        )
    if config.flight.monte_carlo is not None:
        from app.simulation.trial_pool import helper_count

        def progress(trial: int, total: int) -> None:
            _write_stage(directory, f"Monte Carlo {trial}/{total}")

        summary.monte_carlo = run_monte_carlo(
            config, progress=progress, helpers=helper_count
        )
    _write_stage(directory, "saving")
    save_result(
        directory,
        solution,
        summary.model_dump(mode="json"),
        sensors=readings,
        instruments=instruments,
        stage_tracks=stage_tracks,
        tether_tracks=tether_tracks,
    )
