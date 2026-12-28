"""Offline RocketPy dispersion, instrument recording and replay checks."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError
from test_aerodynamics import automatic_payload
from test_design import EXAMPLE, compile_payload, design_payload
from test_jobs import wait_for
from test_terrain import environment as terrain_environment
from test_terrain import grid
from test_weather import environment as weather_environment
from test_weather import profile

from app.bridge import DesktopBridge
from app.schemas import (
    FlightConfig,
    FlightSummary,
    MonteCarloConfig,
    MonteCarloDraw,
    MonteCarloTrial,
    RocketDesign,
    SensorConfig,
    SensorSuite,
    SimulationConfig,
)
from app.simulation.engine import (
    build_simulation,
    run_simulation,
    sample_flight,
    sensor_readings,
    summarize_flight,
)
from app.simulation.jobs import JobManager
from app.simulation.monte_carlo import run_monte_carlo, sample_inputs, summarize_trials
from app.simulation.worker import _write_stage
from app.storage import read_json


def analysis_design():
    payload = design_payload()
    for name in ("monte-carlo", "sensors"):
        payload["flight"][name.replace("-", "_")] = read_json(
            EXAMPLE.with_name(f"{name}.json")
        )
    payload["flight"]["monte_carlo"]["samples"] = 3
    return RocketDesign.model_validate_json(json.dumps(payload))


class AnalysisConfigTests(unittest.TestCase):
    def test_disabled_defaults_and_enabled_round_trip(self):
        original = RocketDesign.model_validate_json(EXAMPLE.read_bytes())
        self.assertNotIn("sensors", original.flight.model_dump())
        self.assertNotIn("monte_carlo", original.flight.model_dump())
        design = analysis_design()
        data = design.model_dump_json()
        self.assertEqual(RocketDesign.model_validate_json(data), design)
        self.assertEqual(
            DesktopBridge().preview_design(data)["simulation"]["flight"],
            design.flight.model_dump(mode="json"),
        )

    def test_invalid_settings_are_rejected_before_solving(self):
        for options in (
            {"samples": True},
            {"samples": 1},
            {"samples": 501},
            {"samples": 3, "seed": -1},
            {"samples": 3, "mass_std_pct": -1},
            {"samples": 3, "drag_std_pct": 101},
            {"samples": 3, "wind_east_std_m_s": float("inf")},
        ):
            with self.subTest(options=options), self.assertRaises(ValidationError):
                MonteCarloConfig(**options)
        for sensors in (
            {},
            {"barometer": {"sampling_rate_hz": 0}},
            {"accelerometer": {"sampling_rate_hz": 1001}},
            {"gyroscope": {"sampling_rate_hz": 20, "noise_density": -1}},
            {"barometer": {"sampling_rate_hz": 1000}},
        ):
            with self.subTest(sensors=sensors), self.assertRaises(ValidationError):
                FlightConfig(
                    rail_length=1.0, inclination=90, heading=0, sensors=sensors
                )
        with self.assertRaisesRegex(ValidationError, "6 DOF"):
            FlightConfig(
                rail_length=1,
                inclination=90,
                heading=0,
                simulation_mode="3 DOF",
                sensors=SensorSuite(accelerometer=SensorConfig(sampling_rate_hz=10)),
            )
        config, _ = compile_payload(design_payload())
        data = config.model_dump()
        data["flight"]["monte_carlo"] = {"samples": 2}
        data["environment"].update(
            atmosphere_type="forecast", atmosphere_file="GFS", date=(2025, 1, 1, 0)
        )
        with self.assertRaisesRegex(ValidationError, "frozen weather"):
            SimulationConfig.model_validate(data)


class MonteCarloTests(unittest.TestCase):
    def test_draws_are_seeded_positive_and_prefix_stable(self):
        settings = analysis_design().flight.monte_carlo
        draws = list(sample_inputs(settings))
        settings.samples += 1
        self.assertEqual(list(sample_inputs(settings))[:-1], draws)
        settings.seed += 1
        self.assertNotEqual(next(sample_inputs(settings)), draws[0])
        self.assertEqual(len({d.recovery_seed for d in draws}), 3)
        for draw in draws:
            self.assertGreater(draw.mass_factor, 0)
            self.assertGreater(draw.drag_factor, 0)

    def test_offsets_preserve_frozen_profile_and_scale_resolved_airframe(self):
        draw = MonteCarloDraw(
            trial=1,
            recovery_seed=0,
            wind_east_offset_m_s=-1.5,
            wind_north_offset_m_s=2,
            mass_factor=1.1,
            drag_factor=0.9,
        )
        for payload in (design_payload(), automatic_payload()):
            with self.subTest(model=payload.get("automatic_drag")):
                config, _ = compile_payload(payload)
                config.environment = weather_environment(profile())
                before = config.model_dump_json()
                nominal, still = build_simulation(config)
                sampled, wind = build_simulation(config, draw=draw)
                for h in (100, 1000):
                    self.assertAlmostEqual(
                        wind.wind_velocity_x(h), still.wind_velocity_x(h) - 1.5
                    )
                    self.assertAlmostEqual(
                        wind.wind_velocity_y(h), still.wind_velocity_y(h) + 2
                    )
                    self.assertEqual(wind.pressure(h), still.pressure(h))
                self.assertAlmostEqual(sampled.mass, nominal.mass * 1.1)
                self.assertAlmostEqual(
                    sampled.I_11_without_motor, nominal.I_11_without_motor * 1.1
                )
                self.assertEqual(
                    sampled.motor.total_mass(0), nominal.motor.total_mass(0)
                )
                point = (0, 0, 0.3, 1e6, 0, 0, 0)
                for key in ("power_on_drag_7d", "power_off_drag_7d"):
                    self.assertAlmostEqual(
                        getattr(sampled, key)(*point),
                        0.9 * getattr(nominal, key)(*point),
                    )
                self.assertEqual(config.model_dump_json(), before)

    def test_new_spreads_keep_existing_seeded_draws(self):
        settings = analysis_design().flight.monte_carlo
        wider = settings.model_copy(
            update={
                "thrust_std_pct": 3.0,
                "rail_angle_std_deg": 1.0,
                "parachute_drag_std_pct": 10.0,
                "parachute_delay_std_s": 0.2,
            }
        )
        fields = ("recovery_seed", "wind_east_offset_m_s", "mass_factor", "drag_factor")
        for old, new in zip(sample_inputs(settings), sample_inputs(wider), strict=True):
            for field in fields:
                self.assertEqual(getattr(old, field), getattr(new, field))
            self.assertEqual((old.thrust_factor, old.rail_tilt_offset_deg), (1, 0))
            self.assertNotEqual(new.thrust_factor, 1)
            self.assertNotEqual(new.rail_side_offset_deg, 0)
        many = wider.model_copy(update={"samples": 500})
        draws = list(sample_inputs(many))
        thrust = np.array([d.thrust_factor for d in draws])
        self.assertAlmostEqual(thrust.mean(), 1, delta=0.005)
        self.assertAlmostEqual(thrust.std(), 0.03, delta=0.004)
        tilt = np.array(
            [(d.rail_tilt_offset_deg, d.rail_side_offset_deg) for d in draws]
        )
        np.testing.assert_allclose(tilt.std(axis=0), 1, atol=0.12)
        # Reports saved before these inputs existed remain readable.
        old = {
            key: value
            for key, value in draws[0].model_dump().items()
            if key in {"trial", "wind_north_offset_m_s", *fields}
        }
        self.assertEqual(MonteCarloDraw.model_validate(old).parachute_drag_factor, 1)

    def test_rail_offsets_rotate_the_launch_direction_by_the_sampled_angle(self):
        def direction(flight):
            i, h = np.radians([flight.inclination, flight.heading])
            return np.array([np.cos(i) * np.sin(h), np.cos(i) * np.cos(h), np.sin(i)])

        base = dict(trial=1, recovery_seed=0, mass_factor=1.0, drag_factor=1.0)
        base |= dict(wind_east_offset_m_s=0.0, wind_north_offset_m_s=0.0)
        for inclination, heading in ((90, 0), (85, 350), (60, 120)):
            flight = FlightConfig(
                rail_length=1, inclination=inclination, heading=heading
            )
            for tilt, side in ((2, 0), (-7, 0), (0, 3), (3, -4), (0, 0)):
                with self.subTest(inclination=inclination, tilt=tilt, side=side):
                    draw = MonteCarloDraw(
                        **base, rail_tilt_offset_deg=tilt, rail_side_offset_deg=side
                    )
                    moved = sample_flight(flight, draw)
                    cosine = direction(flight) @ direction(moved)
                    self.assertAlmostEqual(
                        np.degrees(np.arccos(min(cosine, 1))),
                        np.hypot(tilt, side),
                        places=5,
                    )
                    self.assertLessEqual(moved.inclination, 90)
                    if not side and inclination + tilt <= 90:
                        self.assertAlmostEqual(moved.inclination, inclination + tilt)

    def test_thrust_and_parachute_factors_change_only_their_inputs(self):
        config, _ = compile_payload(design_payload())
        config.rocket.parachutes[0].lag = 0.5
        before = config.model_dump_json()
        base = dict(trial=1, recovery_seed=0, mass_factor=1.0, drag_factor=1.0)
        base |= dict(wind_east_offset_m_s=0.0, wind_north_offset_m_s=0.0)
        draw = MonteCarloDraw(
            **base,
            thrust_factor=1.1,
            parachute_drag_factor=0.8,
            parachute_delay_offset_s=-2.0,
        )
        nominal, _ = build_simulation(config)
        sampled, _ = build_simulation(config, draw=draw)
        for time in (0.02, 0.4, 0.95):
            self.assertAlmostEqual(
                sampled.motor.thrust(time), 1.1 * nominal.motor.thrust(time)
            )
            self.assertAlmostEqual(
                sampled.motor.total_mass(time), nominal.motor.total_mass(time)
            )
        self.assertEqual(sampled.motor.burn_time, nominal.motor.burn_time)
        chute, original = sampled.parachutes[0], nominal.parachutes[0]
        self.assertAlmostEqual(chute.cd_s, 0.8 * original.cd_s)
        self.assertEqual((original.lag, chute.lag), (0.5, 0))
        self.assertEqual(config.model_dump_json(), before)
        # Reshaped and clipped curves scale from the values actually flown.
        for change in (
            {"reshape_thrust_curve": (1.5, 80.0)},
            {"burn_time": (0.1, 0.8)},
        ):
            with self.subTest(change=change):
                config.motor = config.motor.model_copy(update=change)
                nominal, _ = build_simulation(config)
                sampled, _ = build_simulation(config, draw=draw)
                self.assertAlmostEqual(
                    sampled.motor.total_impulse, 1.1 * nominal.motor.total_impulse
                )
                self.assertAlmostEqual(
                    sampled.motor.burn_out_time, nominal.motor.burn_out_time
                )

    def test_zero_spread_matches_nominal_terrain_flight(self):
        config, _ = compile_payload(design_payload())
        config.environment = terrain_environment(grid(118))
        config.flight.monte_carlo = MonteCarloConfig(samples=2)
        rocket, environment = build_simulation(config)
        nominal = summarize_flight(run_simulation(rocket, environment, config.flight))
        stages = []
        report = run_monte_carlo(config, progress=lambda i, n: stages.append((i, n)))
        self.assertEqual(stages, [(1, 2), (2, 2)])
        self.assertEqual(report.apogee_agl_m.std, 0)
        self.assertEqual(report.apogee_agl_m.mean, nominal["apogee_agl_m"])
        self.assertEqual(report.impact_y_m.mean, nominal["impact_y_m"])
        self.assertAlmostEqual(nominal["impact_elevation_m"], 118)

    def test_missing_events_do_not_count_as_zero(self):
        settings = MonteCarloConfig(samples=3)
        trials = [
            MonteCarloTrial(
                **draw.model_dump(),
                termination_reason=reason,
                apogee_agl_m=h,
                impact_x_m=x,
                impact_y_m=y,
            )
            for draw, (reason, h, x, y) in zip(
                sample_inputs(settings),
                [
                    ("impact", 10, 3, -4),
                    ("apogee", 20, None, None),
                    ("time_limit", None, None, None),
                ],
                strict=True,
            )
        ]
        report = summarize_trials(settings, trials)
        self.assertEqual(report.apogee_agl_m.count, 2)
        self.assertEqual(report.apogee_agl_m.mean, 15)
        self.assertEqual(report.apogee_agl_m.std, 5)
        self.assertAlmostEqual(report.apogee_agl_m.p95, 19.5)
        self.assertEqual(report.impact_distance_m.count, 1)
        self.assertEqual(report.impact_distance_m.p50, 5)
        config, _ = compile_payload(design_payload())
        config.flight.monte_carlo = MonteCarloConfig(samples=2)
        config.flight.max_time = 0.5
        short = run_monte_carlo(config, progress=lambda *_: None)
        self.assertIsNone(short.impact_x_m)
        self.assertIsNone(short.apogee_agl_m)


class SensorReplayTests(unittest.TestCase):
    def test_independent_clocks_include_endpoints_without_changing_the_solution(self):
        config, _ = compile_payload(design_payload())
        config.flight.initial_solution = (0.07, 0, 0, 140, 0, 0, 5, 1, 0, 0, 0, 0, 0, 0)
        config.flight.max_time = 0.29
        rocket, environment = build_simulation(config)
        flight = run_simulation(rocket, environment, config.flight)
        before = flight.solution_array.copy()
        suite = SensorSuite(
            barometer=SensorConfig(
                sampling_rate_hz=100,
                position_m=rocket.center_of_dry_mass_position,
            ),
            gyroscope=SensorConfig(sampling_rate_hz=20),
        )
        readings = sensor_readings(flight, suite)
        np.testing.assert_array_equal(before, flight.solution_array)
        np.testing.assert_array_equal(
            readings["barometer"][:, 0], np.arange(7, 30) / 100
        )
        self.assertAlmostEqual(readings["barometer"][0, 1], environment.pressure(140))
        np.testing.assert_array_equal(
            readings["gyroscope"][:, 0], [0.1, 0.15, 0.2, 0.25]
        )

    def test_seed_bias_and_sampling_do_not_leak_between_flights(self):
        config, _ = compile_payload(design_payload())
        config.flight.max_time = 1
        rocket, environment = build_simulation(config)

        def measure(bias=0, noise=0, seed=42):
            config.flight.sensors = SensorSuite(
                seed=seed,
                barometer=SensorConfig(
                    sampling_rate_hz=25,
                    constant_bias=bias,
                    noise_density=noise,
                ),
            )
            flight = run_simulation(rocket, environment, config.flight)
            return sensor_readings(flight, config.flight.sensors)["barometer"]

        baseline = measure()
        np.testing.assert_allclose(np.diff(baseline[:, 0]), 0.04, atol=1e-7)
        np.testing.assert_allclose(measure(bias=-3)[:, 1], baseline[:, 1] - 3)
        noisy = measure(noise=0.5)
        np.testing.assert_array_equal(noisy, measure(noise=0.5))
        self.assertFalse(np.array_equal(noisy, measure(noise=0.5, seed=43)))
        self.assertEqual(len(rocket.sensors), 0)
        self.assertTrue(config.flight.time_overshoot)

    def test_recorded_pressure_replays_through_a_test_altimeter(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            JobManager(Path(temporary)) as manager,
        ):
            root = Path(temporary)
            design = analysis_design()
            run_id = manager.submit_design(design)["run_id"]
            record = wait_for(manager, run_id, timeout=60)
            self.assertEqual(record["state"], "succeeded", record)
            summary = FlightSummary.model_validate(manager.get_summary(run_id))
            self.assertEqual(summary.monte_carlo.impact_x_m.count, 3)
            self.assertEqual(len(summary.sensor_samples), 3)
            self.assertEqual(
                FlightSummary.model_validate_json(summary.model_dump_json()), summary
            )
            recorded = manager.export_csv(
                run_id, root / "sensors.csv", source="sensors"
            )
            with recorded.open(encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            times = np.array([float(row["time_s"]) for row in rows])
            self.assertTrue(np.all(np.diff(times) > 0))
            self.assertTrue(any(row["pressure_pa"] == "" for row in rows))
            self.assertTrue(all(row["az_m_s2"] and row["wz_rad_s"] for row in rows))
            # A test-only altimeter estimates peak time solely from noisy pressure.
            pressure = [
                (float(r["pressure_pa"]), float(r["time_s"]))
                for r in rows
                if r["pressure_pa"]
            ]
            np.testing.assert_allclose(
                np.diff([t for _, t in pressure]), 0.04, atol=1e-7
            )
            self.assertAlmostEqual(min(pressure)[1], summary.apogee_time_s, delta=0.5)
            trials = manager.export_csv(
                run_id, root / "trials.csv", source="monte_carlo"
            )
            with trials.open(encoding="utf-8") as file:
                samples = list(csv.DictReader(file))
            self.assertEqual(len(samples), 3)
            self.assertEqual(
                float(samples[1]["impact_x_m"]),
                summary.monte_carlo.trials[1].impact_x_m,
            )
            with self.assertRaises(FileExistsError):
                manager.export_csv(run_id, recorded, source="monte_carlo")
            replay_id = manager.rerun(run_id)["run_id"]
            replay = wait_for(manager, replay_id, timeout=60)
            self.assertEqual(replay["state"], "succeeded", replay)
            self.assertEqual(
                manager.get_summary(run_id), manager.get_summary(replay_id)
            )
            repeated = manager.export_csv(
                replay_id, root / "again.csv", source="sensors"
            )
            self.assertEqual(recorded.read_bytes(), repeated.read_bytes())

    def test_progress_retries_only_transient_windows_lock_errors(self):
        lock = PermissionError()
        lock.winerror = 32
        with patch("app.storage.atomic_json", side_effect=[lock, None]) as write:
            _write_stage(Path("unused"), "Monte Carlo 2/5")
            self.assertEqual(write.call_count, 2)
        with (
            patch("app.storage.atomic_json", side_effect=PermissionError()),
            self.assertRaises(PermissionError),
        ):
            _write_stage(Path("unused"), "saving")
        # Zero wind std must not serialize signed -0.0 offsets.
        zero_draws = list(sample_inputs(MonteCarloConfig(samples=5, seed=7)))
        for draw in zero_draws:
            self.assertNotIn("-0.0", draw.model_dump_json())
