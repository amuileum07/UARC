"""Body-axis drag at incidence, including RocketPy's rail and free-flight loads."""

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from test_aerodynamics import automatic_payload
from test_compressible_drag import compressible_payload
from test_design import compile_payload, design_payload

from app.aerodynamics import drag_coefficients
from app.incidence_drag import axial_drag_factor, axial_flow_direction
from app.schemas import SimulationConfig
from app.simulation.engine import build_simulation, run_simulation


def vertical_flight(wind, mode):
    payload = automatic_payload()
    payload["angle_of_attack_drag"] = mode
    payload["flight"].update(inclination=90, heading=0, max_time_step=0.01, max_time=2)
    payload["environment"].update(
        atmosphere_type="custom_atmosphere", wind_u=wind, wind_v=0
    )
    config, _ = compile_payload(payload)
    rocket, env = build_simulation(config)
    if wind == 0:
        # Remove lateral Coriolis drift so the entire ascent interval is axial.
        env.earth_rotation_vector = (0.0, 0.0, 0.0)
    return rocket, run_simulation(rocket, env, config.flight)


class IncidenceDragTests(unittest.TestCase):
    def test_axial_factor_knots_midpoints_and_flow_reversal(self):
        for degrees, factor in ((0, 1), (8.5, 1.15), (17, 1.3), (53.5, 0.65), (90, 0)):
            with self.subTest(degrees=degrees):
                angle = math.radians(degrees)
                self.assertAlmostEqual(axial_drag_factor(angle, 0), factor)
                self.assertAlmostEqual(axial_drag_factor(0, -angle), factor)
                self.assertAlmostEqual(
                    axial_drag_factor(math.pi - angle, -math.pi), -factor
                )
        for invalid in (math.nan, math.inf, -3.2):
            with self.assertRaises(ValueError):
                axial_drag_factor(0, invalid)

    def test_total_incidence_is_independent_of_wind_azimuth(self):
        # RocketPy uses two atan2 angles with a common denominator vz.
        single = axial_drag_factor(0, math.atan2(5, 10))
        for vz in (-10, 10):
            for vx, vy in ((3, 4), (-4, 3), (4, -3)):
                self.assertAlmostEqual(
                    axial_drag_factor(math.atan2(vy, vz), math.atan2(vx, vz)),
                    math.copysign(single, vz),
                )

    def test_drag_and_lift_oppose_motion_in_either_direction(self):
        """A tail-first rocket is slowed exactly like a nose-first one, never sped up."""
        for mode in ("off", "niskanen_v1"):
            for increments in (
                [],
                [
                    {
                        "filename": "camera.csv",
                        "sha256": "a" * 64,
                        "reference_area_m2": 0.001,
                        "mach_delta_cd": [[0, 0.5], [1, 0.5]],
                    }
                ],
            ):
                payload = design_payload()
                payload["angle_of_attack_drag"] = mode
                payload["component_drag"] = increments
                config, _ = compile_payload(payload)
                rocket, env = build_simulation(config)
                flight = run_simulation(
                    rocket, env, config.flight.model_copy(update={"max_time": 0.1})
                )

                def load(degrees, flight=flight, env=env):
                    half = math.radians(degrees) / 2
                    state = [0, 0, 500, 0, 0, 60, math.cos(half), math.sin(half)]
                    rates = flight.u_dot_generalized(50, [*state, 0, 0, 0, 0, 0])
                    return rates[5] + env.gravity.get_value_opt(500), math.hypot(
                        rates[3], rates[4]
                    )

                with self.subTest(mode=mode, increments=bool(increments)):
                    for degrees in (0, 5, 30, 60, 89):
                        ahead, side = load(degrees)
                        back, back_side = load(180 - degrees)
                        self.assertLess(ahead, 0)
                        self.assertAlmostEqual(back, ahead, delta=2e-2 * abs(ahead))
                        self.assertAlmostEqual(
                            back_side, side, delta=0.05 + 0.02 * side
                        )

    def test_uncorrected_drag_keeps_its_size_up_to_80_degrees(self):
        for degrees in (0, 45, 79.9):
            self.assertEqual(axial_flow_direction(math.radians(degrees), 0), 1)
            self.assertEqual(axial_flow_direction(0, math.radians(180 - degrees)), -1)
        self.assertEqual(axial_flow_direction(math.pi / 2, 0), 0)

    def test_zero_incidence_preserves_both_automatic_models_and_thrust_phases(self):
        for payload, machs in (
            (automatic_payload(), (0, 0.3, 0.7)),
            (compressible_payload(), (0, 0.3, 0.9, 1, 1.2, 3)),
        ):
            config, _ = compile_payload(payload)
            rocket, _ = build_simulation(config)
            for mach in machs:
                with self.subTest(model=payload["automatic_drag"], mach=mach):
                    re = mach * 1e6
                    cd0 = drag_coefficients(config.rocket.automatic_drag, mach, re)
                    for callback, expected in (
                        (rocket.power_on_drag_7d, cd0.total_on),
                        (rocket.power_off_drag_7d, cd0.total_off),
                    ):
                        self.assertEqual(callback(0, 0, mach, re, 0, 0, 0), expected)
                        if mach:
                            self.assertAlmostEqual(
                                callback(0, math.radians(17), mach, re, 0, 0, 0),
                                1.3 * expected,
                            )

    def test_old_frozen_run_keeps_its_original_off_axis_drag(self):
        config, _ = compile_payload(automatic_payload())
        frozen = config.model_dump(mode="json")
        self.assertEqual(frozen["rocket"].pop("angle_of_attack_drag"), "niskanen_v1")
        old = SimulationConfig.model_validate_json(json.dumps(frozen))
        rocket, _ = build_simulation(old)
        self.assertEqual(
            rocket.power_on_drag_7d(0.2, 0.1, 0.2, 2e5, 0, 0, 0),
            rocket.power_on_drag_7d(0, 0, 0.2, 2e5, 0, 0, 0),
        )

    def test_manual_curves_preserve_measured_angles_unless_explicitly_enabled(self):
        with tempfile.TemporaryDirectory() as directory:
            table = Path(directory) / "drag.csv"
            table.write_text(
                "alpha,mach,cd\n0,0,0.3\n0,0.2,0.4\n0.2,0,0.8\n0.2,0.2,0.9\n",
                encoding="ascii",
            )
            payload = design_payload()
            payload["power_on_drag"] = str(table)
            point = (0.2, 0, 0.2, 2e5, 0, 0, 0)
            manual, _ = compile_payload(payload)
            rocket, _ = build_simulation(manual)
            self.assertEqual(rocket.power_on_drag_7d(*point), 0.9)
            self.assertEqual(rocket.power_off_drag_7d(*point), 0.5)

            payload["angle_of_attack_drag"] = "niskanen_v1"
            corrected, _ = compile_payload(payload)
            rocket, _ = build_simulation(corrected)
            factor = axial_drag_factor(0.2, 0)
            self.assertAlmostEqual(rocket.power_on_drag_7d(*point), 0.4 * factor)
            self.assertAlmostEqual(rocket.power_off_drag_7d(*point), 0.5 * factor)

    def test_zero_incidence_trajectory_is_unchanged_through_burnout(self):
        _, old = vertical_flight(0, "off")
        _, corrected = vertical_flight(0, "auto")
        self.assertGreater(corrected.time[-1], 1)
        np.testing.assert_array_equal(corrected.solution_array, old.solution_array)

    def test_crosswind_increases_axial_load_on_and_just_off_the_rail(self):
        _, old = vertical_flight(2, "off")
        rocket, flight = vertical_flight(2, "auto")
        self.assertLess(flight.out_of_rail_velocity, old.out_of_rail_velocity)
        exit_index = np.searchsorted(flight.time, flight.out_of_rail_time)
        for index in (exit_index - 1, exit_index + 1):
            t = flight.time[index]
            with self.subTest(t=t):
                angle = flight.angle_of_attack(t)
                self.assertTrue(10 < angle < 17)
                cd0 = rocket.power_on_drag_7d(
                    0, 0, flight.mach_number(t), flight.reynolds_number(t), 0, 0, 0
                )
                # Recover CA independently from RocketPy's actual body-axis force.
                ca = -flight.R3(t) / (flight.dynamic_pressure(t) * rocket.area)
                u = angle / 17
                self.assertGreater(ca, cd0)
                self.assertAlmostEqual(ca / cd0, 1 + 0.3 * u**2 * (3 - 2 * u))
