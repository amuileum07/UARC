"""CP and static margin checks against closed forms and the flight model."""

import json
import tempfile
import unittest
from pathlib import Path

from test_design import compile_payload, design_payload
from test_jobs import simulation_config

from app.bridge import DesktopBridge
from app.simulation.engine import build_simulation
from app.simulation.jobs import JobManager
from app.stability import stability_report


def without(payload, *surface_types):
    payload["components"] = [
        c
        for c in payload["components"]
        if c.get("surface", {}).get("surface_type") not in surface_types
    ]
    payload.pop("joints", None)
    return payload


class StabilityTests(unittest.TestCase):
    def test_margin_matches_the_rocket_that_flies(self):
        config, _ = compile_payload(design_payload())
        report = stability_report(config)
        rocket, _ = build_simulation(config)
        self.assertEqual(report.status, "stable")
        self.assertTrue(report.includes_motor)
        for time, point in (
            (0, report.ignition),
            (rocket.motor.burn_out_time, report.burnout),
        ):
            self.assertAlmostEqual(
                point.margin_calibers,
                rocket.stability_margin(report.mach, time),
                places=9,
            )
        self.assertLessEqual(
            report.minimum_margin_calibers, report.ignition.margin_calibers
        )

    def test_conical_nose_alone_is_unstable_at_two_thirds_of_its_length(self):
        payload = without(
            design_payload(), "trapezoidal_fins", "elliptical_fins", "tail"
        )
        nose = next(c for c in payload["components"] if "surface" in c)["surface"]
        nose.clear()
        nose.update(
            surface_type="nose",
            position=0.8,
            rocket_radius=0.025,
            base_radius=0.025,
            length=0.2,
            kind="conical",
        )
        report = stability_report(compile_payload(payload)[0])
        self.assertAlmostEqual(report.center_of_pressure_m, 0.8 - 0.2 * 2 / 3)
        self.assertEqual(report.status, "unstable")
        self.assertLess(report.minimum_margin_calibers, 0)

    def test_airframe_without_aerodynamic_surfaces_has_no_margin(self):
        payload = without(
            design_payload(), "nose", "trapezoidal_fins", "elliptical_fins", "tail"
        )
        payload["motor"] = None
        report = stability_report(compile_payload(payload)[0])
        self.assertEqual(report.status, "undefined")
        self.assertIsNone(report.center_of_pressure_m)
        self.assertIsNone(report.minimum_margin_calibers)
        self.assertFalse(report.includes_motor)

    def test_every_motor_type_moves_the_flight_center_of_mass(self):
        for kind in ("generic", "solid", "liquid", "hybrid"):
            with self.subTest(kind=kind):
                config = simulation_config(kind)
                report = stability_report(config)
                rocket, _ = build_simulation(config)
                self.assertAlmostEqual(
                    report.ignition.center_of_mass_m, rocket.center_of_mass(0)
                )

    def test_preview_reads_imported_thrust_and_survives_a_missing_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with JobManager(root) as jobs:
                bridge = DesktopBridge(jobs)
                payload = design_payload()
                curve = payload["motor"]["thrust_source"]
                expected = bridge.preview_design(json.dumps(payload))["stability"]
                (root / "inputs" / "thrust.csv").write_text(
                    "\n".join(f"{t},{f}" for t, f in curve)
                )
                payload["motor"]["thrust_source"] = "thrust.csv"
                preview = bridge.preview_design(json.dumps(payload))
                self.assertEqual(preview["stability_error"], "")
                self.assertAlmostEqual(
                    preview["stability"]["minimum_margin_calibers"],
                    expected["minimum_margin_calibers"],
                    places=6,
                )
                payload["motor"]["thrust_source"] = "missing.csv"
                preview = bridge.preview_design(json.dumps(payload))
                self.assertIsNone(preview["stability"])
                self.assertIn("missing.csv", preview["stability_error"])
                self.assertGreater(
                    preview["mass_properties"]["effective"]["mass_kg"], 0
                )


if __name__ == "__main__":
    unittest.main()
