"""Igniter circuit current and its effect on Monte Carlo recovery."""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from pydantic import ValidationError
from test_design import compile_payload, design_payload

from app.bridge import DesktopBridge
from app.schemas import MonteCarloDraw
from app.schemas.ignition import IgnitionConfig
from app.simulation.engine import sample_parachutes
from app.simulation.ignition import (
    ignition_report,
    sample_currents,
    unopened_parachutes,
    wire_resistance,
)
from app.simulation.monte_carlo import run_monte_carlo
from app.storage_telemetry import write_csv_stream

CIRCUIT = {
    "battery_voltage_v": 7.4,
    "battery_resistance_ohm": 0.1,
    "connection_resistance_ohm": 0.1,
    "igniter_resistance_ohm": 1.5,
    "required_current_a": 1.0,
}
# Far below and far above any sampled value, so the outcome is certain.
DEAD = CIRCUIT | {"required_current_a": 100.0}


class CircuitTests(unittest.TestCase):
    def test_wire_matches_published_ohms_per_kilometre(self):
        # HyperPhysics wire table, 20 °C. One conductor.
        for awg, ohms in ((24, 84.2), (22, 52.7), (20, 33.2), (18, 20.9), (10, 3.28)):
            with self.subTest(awg=awg):
                one_way = wire_resistance(1000, awg) / 2
                self.assertAlmostEqual(one_way / ohms, 1, delta=0.006)

    def test_nominal_values_follow_ohms_law(self):
        r = ignition_report(IgnitionConfig(**CIRCUIT))
        self.assertAlmostEqual(r.total_resistance_ohm, 1.7)
        self.assertAlmostEqual(r.current_a, 7.4 / 1.7)
        self.assertAlmostEqual(r.battery_terminal_v, 7.4 - 0.1 * 7.4 / 1.7)
        self.assertAlmostEqual(r.p05_current_a, r.current_a)
        self.assertEqual(r.failures, 0)
        # Adding exactly the spare resistance reaches the required current.
        limit = CIRCUIT | {"connection_resistance_ohm": 0.1 + r.spare_resistance_ohm}
        self.assertAlmostEqual(ignition_report(IgnitionConfig(**limit)).current_a, 1.0)
        self.assertLess(ignition_report(IgnitionConfig(**DEAD)).spare_resistance_ohm, 0)
        self.assertEqual(ignition_report(IgnitionConfig(**DEAD)).failures, 100_000)

    def test_failure_share_matches_the_analytic_probability(self):
        # Only the voltage varies: it fails below 5.0 V, one deviation under the mean.
        r = ignition_report(
            IgnitionConfig(
                battery_voltage_v=6.0,
                battery_voltage_std_v=1.0,
                igniter_resistance_ohm=5.0,
                required_current_a=1.0,
            )
        )
        self.assertAlmostEqual(r.failures / r.samples, 0.158655, delta=0.004)

    def test_draws_are_seeded_prefix_stable_and_keep_the_mean_resistance(self):
        circuit = IgnitionConfig(
            **CIRCUIT
            | {
                "battery_voltage_std_v": 0.3,
                "connection_std_pct": 80,
                "igniter_std_pct": 10,
            }
        )
        few = sample_currents(circuit, seed=7, samples=5, circuits=2)
        more = sample_currents(circuit, seed=7, samples=9, circuits=2)
        np.testing.assert_array_equal(more[:5], few)
        other = sample_currents(circuit, seed=8, samples=5, circuits=2)
        self.assertFalse(np.array_equal(other, few))
        self.assertFalse(np.array_equal(few[:, 0], few[:, 1]))
        steady = circuit.model_copy(update={"battery_voltage_std_v": 0.0})
        ohms = 7.4 / sample_currents(steady, seed=0, samples=200_000, circuits=1)
        self.assertAlmostEqual(float(ohms.mean()), 1.7, delta=0.003)

    def test_invalid_circuits_are_rejected(self):
        for change in (
            {"battery_voltage_v": 0},
            {"igniter_resistance_ohm": 0},
            {"required_current_a": 0},
            {"wire_length_m": -1},
            {"wire_awg": 41},
            {"connection_std_pct": 301},
        ):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                IgnitionConfig(**CIRCUIT | change)


def flight(circuit, samples=3):
    payload = design_payload()
    payload["flight"]["monte_carlo"] = {"samples": samples, "seed": 3}
    if circuit:
        payload["flight"]["ignition"] = circuit
    config, _ = compile_payload(payload)
    return config


class RecoveryTests(unittest.TestCase):
    def test_only_the_named_parachutes_are_removed(self):
        body = flight(None).rocket
        chute = body.parachutes[0]
        body = body.model_copy(
            update={
                "parachutes": [
                    chute,
                    chute.model_copy(update={"cd_s": 2.0, "name": "second"}),
                ]
            }
        )
        draw = MonteCarloDraw(
            trial=1,
            recovery_seed=0,
            wind_east_offset_m_s=0,
            wind_north_offset_m_s=0,
            mass_factor=1,
            drag_factor=1,
            unopened_parachutes=[1],
        )
        self.assertEqual(
            [c.name for c in sample_parachutes(body, draw).parachutes], ["second"]
        )

    def test_failed_circuits_reach_the_flights_and_the_csv(self):
        def run(circuit):
            return run_monte_carlo(flight(circuit), progress=lambda *_: None)

        plain, good, dead = run(None), run(CIRCUIT), run(DEAD)
        self.assertEqual(plain.trials, good.trials)
        for opened, failed in zip(plain.trials, dead.trials, strict=True):
            self.assertEqual(failed.unopened_parachutes, [1])
            self.assertEqual(failed.apogee_agl_m, opened.apogee_agl_m)
            self.assertEqual(failed.termination_reason, "impact")
            self.assertNotEqual(failed.impact_x_m, opened.impact_x_m)
        self.assertNotIn("unopened_parachutes", plain.trials[0].model_dump())
        for report, text in ((plain, ""), (dead, "1")):
            out = io.StringIO()
            write_csv_stream(
                Path(), "monte_carlo", {"monte_carlo": report.model_dump()}, out
            )
            rows = list(csv.DictReader(io.StringIO(out.getvalue())))
            self.assertEqual({r["unopened_parachutes"] for r in rows}, {text})

    def test_trials_use_the_flight_seed(self):
        circuit = IgnitionConfig(
            **CIRCUIT | {"battery_voltage_v": 1.7, "battery_voltage_std_v": 0.3}
        )
        found = unopened_parachutes(circuit, seed=1, samples=400, parachutes=2)
        # The mean sits on the limit and both circuits share the battery.
        self.assertAlmostEqual(sum(map(bool, found)) / 400, 0.5, delta=0.08)
        self.assertTrue(all(item in ([], [1, 2]) for item in found))
        self.assertNotEqual(
            found, unopened_parachutes(circuit, seed=2, samples=400, parachutes=2)
        )

    def test_preview_reports_the_circuit(self):
        payload = design_payload()
        self.assertIsNone(
            DesktopBridge().preview_design(json.dumps(payload))["ignition"]
        )
        payload["flight"]["ignition"] = CIRCUIT
        shown = DesktopBridge().preview_design(json.dumps(payload))["ignition"]
        self.assertAlmostEqual(shown["current_a"], 7.4 / 1.7)

    def test_a_run_saves_the_circuit_report(self):
        from test_jobs import wait_for

        from app.simulation.jobs import JobManager

        config = flight(CIRCUIT)
        config.flight.monte_carlo = None
        with tempfile.TemporaryDirectory() as tmp, JobManager(Path(tmp)) as jobs:
            run = jobs.submit(config)["run_id"]
            self.assertEqual(wait_for(jobs, run)["state"], "succeeded")
            self.assertEqual(jobs.get_summary(run)["ignition"]["failures"], 0)


if __name__ == "__main__":
    unittest.main()
