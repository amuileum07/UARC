"""Ejection charge against closed-form gas laws, and its effect on a staged flight."""

import math
import unittest

import numpy as np
from test_design import compile_payload
from test_staging import two_stage_design_payload

from app.schemas import EjectionChargeConfig, MonteCarloConfig
from app.simulation.ejection import GAMMA, fire_charge
from app.simulation.monte_carlo import run_monte_carlo
from app.simulation.multistage import run_multistage_simulation

AIR = {"ambient_pa": 101325.0, "ambient_k": 288.15}


def charge(**changes):
    return EjectionChargeConfig(
        **{
            "charge_mass_g": 0.4,
            "bay_diameter_m": 0.05,
            "bay_length_m": 0.1,
            "stroke_m": 0.05,
            **changes,
        }
    )


class EjectionChargeTests(unittest.TestCase):
    def test_closed_bay_reaches_the_published_ideal_gas_pressure(self):
        """0.6 g in 3.48 x 22 cm: m R T / V with the common 22.16 / 3307 constants."""
        energy = 22.16 * 5.380320 * 3307 / 1.8
        self.assertAlmostEqual(energy, 219000, delta=500)
        held = charge(
            charge_mass_g=0.6,
            bay_diameter_m=0.0348,
            bay_length_m=0.22,
            shear_pins=50,
            gas_energy_j_kg=energy,
        )
        outcome = fire_charge(held, **AIR, reduced_mass_kg=0.5)
        self.assertFalse(outcome.separated)
        volume = math.pi * 0.0348**2 / 4 * 0.22
        expected = 0.0006 * energy / volume
        self.assertAlmostEqual(
            outcome.peak_pressure_pa, expected, delta=2e-4 * expected
        )
        self.assertAlmostEqual(expected / 6894.76, 91, delta=1)
        force = expected * math.pi * 0.0348**2 / 4
        self.assertAlmostEqual(outcome.margin, force / 5020, places=4)

    def test_exit_speed_matches_the_work_of_an_adiabatic_expansion(self):
        """A charge that burns at once does only expansion work against the air."""
        quick = charge(shear_pins=0, friction_n=0, burn_time_s=1e-4, stroke_m=0.08)
        for mass in (0.2, 2.0, 40.0):
            outcome = fire_charge(quick, **AIR, reduced_mass_kg=mass)
            area = math.pi * 0.05**2 / 4
            volume = area * 0.1
            start = AIR["ambient_pa"] + 0.0004 * quick.gas_energy_j_kg / volume
            work = (
                start * volume / (GAMMA - 1) * (1 - (0.1 / 0.18) ** (GAMMA - 1))
                - AIR["ambient_pa"] * area * 0.08
            )
            with self.subTest(mass=mass):
                self.assertTrue(outcome.separated)
                self.assertAlmostEqual(
                    0.5 * mass * outcome.relative_speed_m_s**2, work, delta=0.01 * work
                )

    def test_pins_friction_leaks_and_outside_forces(self):
        base = fire_charge(charge(), **AIR, reduced_mass_kg=0.5)
        self.assertTrue(base.separated)
        self.assertGreater(base.margin, 2)
        # Pins and friction only cost energy; a hole loses gas; drag may help or hold.
        for change in ({"friction_n": 200.0}, {"vent_area_mm2": 60.0}):
            weaker = fire_charge(charge(**change), **AIR, reduced_mass_kg=0.5)
            self.assertLess(weaker.relative_speed_m_s, base.relative_speed_m_s)
        pulled = fire_charge(charge(), **AIR, reduced_mass_kg=0.5, pull_n=100)
        self.assertGreater(pulled.relative_speed_m_s, base.relative_speed_m_s)
        pushed = fire_charge(charge(), **AIR, reduced_mass_kg=0.5, pull_n=-2000)
        self.assertFalse(pushed.separated)
        # Strong pins hold; high drag on the lower stage alone can open the joint.
        self.assertFalse(
            fire_charge(charge(shear_pins=12), **AIR, reduced_mass_kg=0.5).separated
        )
        self.assertTrue(
            fire_charge(
                charge(charge_mass_g=0.001), **AIR, reduced_mass_kg=0.5, pull_n=400
            ).separated
        )
        # Friction can also stop a coupler that is far too long.
        stuck = fire_charge(
            charge(shear_pins=0, friction_n=250, stroke_m=2.0),
            **AIR,
            reduced_mass_kg=0.5,
        )
        self.assertFalse(stuck.separated)
        self.assertGreater(stuck.margin, 1)

    def flight(self, **separation):
        payload = two_stage_design_payload()
        payload["stages"][0]["separation"].update(separation)
        config, _ = compile_payload(payload)
        return config, run_multistage_simulation(config).summary

    def test_charge_replaces_the_impulse_and_reports_the_joint(self):
        gas = charge().model_dump()
        _, summary = self.flight(charge=gas, impulse_n_s=4.0)
        joint = summary["separations"][0]
        self.assertTrue(joint["separated"])
        self.assertEqual(joint["method"], "charge")
        reduced = joint["impulse_n_s"] / joint["relative_speed_m_s"]
        _, typed = self.flight(impulse_n_s=joint["impulse_n_s"])
        same = typed["separations"][0]
        self.assertEqual(same["method"], "impulse")
        self.assertAlmostEqual(
            same["relative_speed_m_s"], joint["impulse_n_s"] / reduced, places=6
        )
        for a, b in zip(summary["stages"], typed["stages"], strict=True):
            self.assertAlmostEqual(a["impact_x_m"], b["impact_x_m"], places=3)

    def test_failed_separation_keeps_the_stack_and_never_lights_the_upper_motor(self):
        _, summary = self.flight(charge=charge(shear_pins=20).model_dump())
        joint = summary["separations"][0]
        self.assertFalse(joint["separated"])
        self.assertLess(joint["margin"], 1)
        self.assertEqual(joint["impulse_n_s"], 0)
        lower, upper = summary["stages"]
        self.assertFalse(lower["separated"])
        self.assertIsNone(upper["ignition_time_s"])
        # The joined body lands as one: only the distance between the stages remains.
        apart = math.dist(
            (lower["impact_x_m"], lower["impact_y_m"]),
            (upper["impact_x_m"], upper["impact_y_m"]),
        )
        self.assertLess(apart, 1.0)

    def test_offset_push_turns_the_stages_and_keeps_the_common_motion(self):
        config, straight = self.flight(impulse_n_s=4.0)
        _, tilted = self.flight(impulse_n_s=4.0, push_offset_m=0.02)
        self.assertEqual(
            straight["separations"][0]["relative_speed_m_s"],
            tilted["separations"][0]["relative_speed_m_s"],
        )
        self.assertNotAlmostEqual(
            straight["stages"][0]["impact_x_m"],
            tilted["stages"][0]["impact_x_m"],
            places=2,
        )
        self.assertNotIn(
            "push_offset_m", config.stages[0].separation.model_dump(mode="json")
        )

    def test_monte_carlo_varies_the_charge_and_counts_failures(self):
        payload = two_stage_design_payload(upper_motor=False)
        # Nominal margin just above one, so a weaker charge cannot shear the pins.
        payload["stages"][0]["separation"]["charge"] = charge(shear_pins=8).model_dump()
        config, _ = compile_payload(payload)
        nominal = run_multistage_simulation(config).summary["separations"][0]
        config.flight.monte_carlo = MonteCarloConfig(
            samples=6, seed=1, separation_std_pct=25.0
        )
        report = run_monte_carlo(config, progress=lambda *_: None)
        for trial in report.trials:
            factor = trial.separation_factors[0]
            with self.subTest(trial=trial.trial, factor=factor):
                self.assertEqual(
                    trial.failed_separations,
                    [1] if nominal["margin"] * factor < 1 else [],
                )
        self.assertEqual(len({t.separation_factors[0] for t in report.trials}), 6)
        self.assertTrue(any(t.failed_separations for t in report.trials))
        self.assertTrue(any(not t.failed_separations for t in report.trials))

    def test_a_slippery_lower_stage_runs_into_the_upper_one(self):
        """Without a push, a lower stage with less drag closes the gap again."""
        payload = two_stage_design_payload(upper_motor=False)
        separation = payload["stages"][0]["separation"]
        payload["stages"][0].update(power_off_drag=0.0, power_on_drag=0.0)
        payload["stages"][1].update(power_off_drag=3.0, power_on_drag=3.0)
        separation["impulse_n_s"] = 0.0
        config, _ = compile_payload(payload)
        joint = run_multistage_simulation(config).summary["separations"][0]
        self.assertLess(joint["pull_n"], 0)
        self.assertIsNotNone(joint["recontact_time_s"])
        self.assertLess(joint["recontact_time_s"] - joint["time_s"], 2)
        separation["impulse_n_s"] = 6.0
        config, _ = compile_payload(payload)
        pushed = run_multistage_simulation(config).summary["separations"][0]
        self.assertTrue(
            pushed["recontact_time_s"] is None
            or pushed["recontact_time_s"] > joint["recontact_time_s"]
        )
        self.assertTrue(np.isfinite(pushed["relative_speed_m_s"]))


if __name__ == "__main__":
    unittest.main()
