import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from test_design import compile_payload, design_payload
from test_jobs import wait_for

from app.importers.flight_record import climb_record, read_flight_record
from app.schemas import (
    FlightCalibration,
    FlightSummary,
    MonteCarloDraw,
    RocketDesign,
    SimulationConfig,
)
from app.simulation.calibration import fit_flight, fly
from app.simulation.engine import build_simulation
from app.simulation.jobs import JobManager


def rocket_config(**changes) -> SimulationConfig:
    """A 1 km flight whose coast is long enough to show the drag."""
    payload = {
        "environment": {
            "atmosphere_type": "standard_atmosphere",
            "elevation": 100,
            "latitude": 35.5,
            "longitude": 129.2,
        },
        "motor": {
            "motor_type": "generic",
            "thrust_source": [[0, 900], [1.8, 800], [2, 0]],
            "burn_time": 2,
            "propellant_initial_mass": 0.8,
            "dry_mass": 0.6,
            "chamber_radius": 0.03,
            "chamber_height": 0.3,
            "chamber_position": 0.15,
            "nozzle_radius": 0.012,
        },
        "rocket": {
            "radius": 0.05,
            "mass": 7,
            "inertia": [1.6, 1.6, 0.01],
            "center_of_mass_without_motor": 0.9,
            "power_off_drag": 0.6,
            "power_on_drag": 0.6,
        },
        "surfaces": [
            {
                "surface_type": "nose",
                "length": 0.3,
                "kind": "ogive",
                "position": 1.8,
                "base_radius": 0.05,
                "rocket_radius": 0.05,
            },
            {
                "surface_type": "trapezoidal_fins",
                "n": 4,
                "root_chord": 0.15,
                "tip_chord": 0.08,
                "span": 0.1,
                "position": 0.2,
                "rocket_radius": 0.05,
            },
        ],
        "flight": {"rail_length": 4, "inclination": 86, "heading": 0},
    } | changes
    return SimulationConfig.model_validate_json(json.dumps(payload))


def fitted(config, drag=1.2, thrust=1.03) -> FlightCalibration:
    return FlightCalibration(
        drag_factor=drag,
        thrust_factor=thrust,
        drag_std_pct=5,
        thrust_std_pct=2,
        drag_method=config.drag_method,
        thrust_key=config.thrust_key,
        filename="flight.csv",
        sha256="0" * 64,
    )


def altimeter(config, drag, thrust, *, start=7.0):
    """A 20 Hz log with 1 m steps that starts on the pad and includes the descent."""
    flight = config.flight.model_copy(update={"terminate_on_apogee": True})
    climb = fly(config.model_copy(update={"flight": flight}), drag, thrust)
    times = np.arange(-start, climb.apogee_time, 0.05)
    up = np.round(climb.at(times))
    down = np.round(np.maximum(0, up[-1] - 0.5 * np.arange(200)))
    heights = np.concatenate([up, down])
    return 0.05 * np.arange(len(heights)), heights


def with_record(config, record):
    flight = config.flight.model_copy(update={"record": record})
    return config.model_copy(update={"flight": flight})


class RecordTests(unittest.TestCase):
    def read(self, text: str):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.csv"
            path.write_text(text, encoding="utf-8")
            return read_flight_record(path)

    def test_reads_feet_ignores_other_columns_and_keeps_only_the_climb(self):
        rows = [
            (t / 10, 0 if t < 20 else 500 * np.sin((t - 20) / 60)) for t in range(150)
        ]
        text = "event,Altitude_ft,time_s\n" + "".join(
            f",{h / 0.3048},{t}\n" for t, h in rows
        )
        record = self.read(text)
        self.assertEqual(record.observations, 150)
        self.assertAlmostEqual(record.apogee_m, 500, delta=0.5)
        # From 1% of the apogee, just after 2 s, to the top of the sine.
        self.assertAlmostEqual(record.apogee_time_s, 60 * np.pi / 20 - 0.06, delta=0.2)
        self.assertEqual(record.climb[0], (0.0, record.apogee_m * 0.01))

    def test_single_spikes_do_not_become_the_apogee(self):
        times = np.arange(0, 20, 0.05)
        heights = 1000 * np.sin(np.clip(times - 2, 0, None) / 10)
        clean = climb_record(times, heights, "a", "0" * 64)
        heights[[150, -1]] = 9000
        spiked = climb_record(times, heights, "a", "0" * 64)
        self.assertAlmostEqual(spiked.apogee_m, clean.apogee_m, delta=1)
        self.assertLessEqual(len(spiked.climb), 201)

    def test_unusable_records_are_rejected(self):
        header = "time_s,altitude_m\n"
        climb = "".join(f"{t},{30 * t}\n" for t in range(12))
        for text in (
            climb,
            "time_s,altitude_m,altitude_ft\n" + climb,
            header + "0,0\n1,5\n",
            header + climb + "11.5,x\n",
            header + climb + "3,100\n",
            # Sea level heights, and a log that begins in flight.
            header + "".join(f"{t},{300 + 30 * t}\n" for t in range(12)),
            header + "".join(f"{t},{t}\n" for t in range(12)),
        ):
            with self.subTest(text=text[:40]), self.assertRaises(ValueError):
                self.read(text)


class FitTests(unittest.TestCase):
    def test_recovers_the_multipliers_that_made_the_record(self):
        config = rocket_config()
        for drag, thrust in ((1.2, 0.98), (0.85, 1.03)):
            with self.subTest(drag=drag):
                times, heights = altimeter(config, drag, thrust)
                record = climb_record(times, heights, "log.csv", "1" * 64)
                fit = fit_flight(with_record(config, record))
                found = fit.calibration
                # The prior keeps part of the difference on such a short coast.
                self.assertAlmostEqual(found.drag_factor, drag, delta=0.08)
                self.assertLess(
                    abs(100 * np.log(found.drag_factor / drag)), found.drag_std_pct
                )
                self.assertAlmostEqual(found.thrust_factor, thrust, delta=0.015)
                self.assertAlmostEqual(
                    fit.after_apogee_m / fit.measured_apogee_m, 1, delta=0.005
                )
                self.assertGreater(abs(fit.before_apogee_m - fit.measured_apogee_m), 25)
                self.assertAlmostEqual(
                    fit.after_apogee_time_s, fit.measured_apogee_time_s, delta=0.4
                )
                self.assertEqual(fit.notes, [])
                # The factors are absolute: an applied fit is found again.
                again = fit_flight(
                    with_record(config, record).model_copy(
                        update={"calibration": found}
                    )
                )
                self.assertAlmostEqual(
                    again.calibration.drag_factor, found.drag_factor, delta=1e-9
                )
                self.assertAlmostEqual(
                    again.before_apogee_m, fit.after_apogee_m, delta=0.5
                )

    def test_a_record_of_another_flight_is_flagged(self):
        config = rocket_config()
        times, heights = altimeter(config, 1, 1)
        record = climb_record(times, 2 * heights, "log.csv", "1" * 64)
        self.assertTrue(fit_flight(with_record(config, record)).notes)

    def test_a_slow_flight_says_that_it_does_not_show_the_drag(self):
        config = rocket_config()
        heavy = config.rocket.model_copy(update={"mass": 30.0})
        config = config.model_copy(update={"rocket": heavy})
        record = climb_record(*altimeter(config, 1.4, 1), "log.csv", "1" * 64)
        fit = fit_flight(with_record(config, record))
        self.assertGreater(fit.calibration.drag_std_pct, 10)
        self.assertTrue(any("항력을 거의" in note for note in fit.notes))

    def test_a_record_needs_a_motor_and_a_rail(self):
        config = rocket_config()
        record = climb_record(*altimeter(config, 1, 1), "log.csv", "1" * 64)
        data = with_record(config, record).model_dump(mode="json")
        data["motor"] = None
        with self.assertRaisesRegex(ValueError, "needs a motor"):
            SimulationConfig.model_validate_json(json.dumps(data))


class AppliedFactorTests(unittest.TestCase):
    def test_factors_scale_drag_and_thrust_together_with_trial_draws(self):
        config = rocket_config()
        plain, _ = build_simulation(config)
        config = config.model_copy(update={"calibration": fitted(config)})
        draw = MonteCarloDraw(
            trial=1,
            recovery_seed=0,
            wind_east_offset_m_s=0.0,
            wind_north_offset_m_s=0.0,
            mass_factor=1.0,
            drag_factor=1.1,
            thrust_factor=1.02,
        )
        for extra, drag, thrust in ((None, 1.2, 1.03), (draw, 1.32, 1.0506)):
            rocket, _ = build_simulation(config, draw=extra)
            at = (0, 0, 0.3, 1e6, 0, 0, 0)
            for name in ("power_off_drag_7d", "power_on_drag_7d"):
                self.assertAlmostEqual(
                    getattr(rocket, name)(*at) / getattr(plain, name)(*at), drag
                )
            self.assertAlmostEqual(
                rocket.motor.total_impulse / plain.motor.total_impulse, thrust, places=6
            )

    def test_each_factor_is_dropped_when_its_input_changes(self):
        data = design_payload()
        config, report = compile_payload(data)
        self.assertEqual(report["fitted_factors"], [1, 1])
        self.assertNotIn("calibration", config.model_dump())
        data["calibration"] = fitted(config).model_dump()
        config, report = compile_payload(data)
        self.assertEqual(report["fitted_factors"], [1.2, 1.03])
        self.assertTrue(any("flight.csv" in note for note in report["notes"]))
        restored = RocketDesign.model_validate_json(json.dumps(data))
        self.assertEqual(restored.calibration.drag_factor, 1.2)

        other = json.loads(json.dumps(data))
        other["automatic_drag"] = {"model": "transonic_v1"}
        self.assertEqual(
            compile_payload(other)[1]["fitted_factors"],
            [1, 1.03],
        )
        other = json.loads(json.dumps(data))
        other["motor"]["burn_time"] = 0.77
        _, report = compile_payload(other)
        self.assertEqual(report["fitted_factors"], [1.2, 1])
        self.assertTrue(any("motor thrust changed" in n for n in report["notes"]))

    def test_a_renamed_thrust_file_is_the_same_motor(self):
        config = rocket_config()
        keys = set()
        for source in ("inputs/a.eng", "0f.eng"):
            motor = config.motor.model_copy(update={"thrust_source": source})
            keys.add(config.model_copy(update={"motor": motor}).thrust_key)
        self.assertEqual(len(keys), 1)
        self.assertNotIn(config.thrust_key, keys)


class WorkerTests(unittest.TestCase):
    def test_a_run_with_a_record_saves_the_fit(self):
        config = rocket_config()
        record = climb_record(*altimeter(config, 1.15, 1.02), "log.csv", "1" * 64)
        with tempfile.TemporaryDirectory() as folder, JobManager(Path(folder)) as jobs:
            run = jobs.submit(with_record(config, record))["run_id"]
            wait_for(jobs, run, timeout=120)
            self.assertEqual(jobs.get_run(run)["state"], "succeeded")
            summary = FlightSummary.model_validate(jobs.get_summary(run))
            fit = summary.model_dump()["flight_fit"]
        self.assertAlmostEqual(fit["calibration"]["drag_factor"], 1.15, delta=0.08)
        self.assertEqual(len(fit["climb"]), 60)


if __name__ == "__main__":
    unittest.main()
