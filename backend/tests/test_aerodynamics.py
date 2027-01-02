"""Independent equation checks, supported geometry, weather coupling and replay."""

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from pydantic import ValidationError
from test_design import compile_payload, design_payload
from test_jobs import wait_for

from app.aerodynamics import DragFunction, drag_coefficients, skin_friction
from app.design_files import read_design_file, write_design_file
from app.schemas import RocketDesign, SimulationConfig
from app.schemas.aerodynamics import DragGeometry, DragSurface
from app.simulation.engine import build_simulation, run_simulation
from app.simulation.jobs import JobManager
from app.storage import read_json


def automatic_payload():
    payload = design_payload()
    payload["automatic_drag"] = {"model": "subsonic_v1"}
    return payload


class AerodynamicsTests(unittest.TestCase):
    def test_manual_design_keeps_existing_drag_and_mass(self):
        manual, report = compile_payload(design_payload())
        automatic, auto_report = compile_payload(automatic_payload())
        self.assertIsNone(manual.rocket.automatic_drag)
        self.assertIsNone(report["aerodynamics"])
        self.assertEqual(manual.rocket.power_off_drag, 0.5)
        self.assertEqual(manual.rocket.power_on_drag, 0.4)
        self.assertEqual(report["effective"], auto_report["effective"])
        self.assertEqual(automatic.rocket.power_off_drag, 0.5)
        self.assertEqual(automatic.rocket.power_on_drag, 0.4)

    def test_naca_plate_values_and_roughness_limit(self):
        # NACA 793 Appendix C: plate-average Cf, not pipe Darcy friction.
        self.assertAlmostEqual(skin_friction(1e6, 1, 0), 0.004470758, places=8)
        self.assertAlmostEqual(skin_friction(1e8, 1, 0.001), 0.00844774, places=7)
        self.assertGreater(skin_friction(1e8, 1, 1e-4), skin_friction(1e8, 1, 0))
        self.assertTrue(math.isfinite(skin_friction(0, 1, 0)))

    def test_conical_wetted_area_and_hand_calculated_tr11_components(self):
        payload = automatic_payload()
        payload["components"] = payload["components"][:2]
        nose = payload["components"][1]["surface"]
        nose.update(kind="conical")
        nose.pop("haack_c")
        config, _ = compile_payload(payload)
        geometry = config.rocket.automatic_drag
        radius, body, nose_length = 0.025, 0.6, 0.2
        area = 2 * math.pi * radius * body + math.pi * radius * math.hypot(
            radius, nose_length
        )
        self.assertAlmostEqual(
            sum(s.wetted_area_m2 for s in geometry.surfaces), area, places=12
        )
        values = drag_coefficients(geometry, 0.3, 1e6 / 16)
        cf = 0.004470758085611552
        expected_skin = cf * area / (math.pi * radius**2)
        factor = 1 + 60 / 16**3 + 0.0025 * 12
        self.assertAlmostEqual(values.skin_friction, expected_skin, places=12)
        self.assertAlmostEqual(values.form, expected_skin * (factor - 1), places=12)
        self.assertAlmostEqual(
            values.base_off, 0.029 / math.sqrt(expected_skin * factor), places=12
        )
        self.assertAlmostEqual(values.base_on / values.base_off, (1 - 0.4**2) ** 1.5)

    def test_reference_geometry_and_material_density_do_not_assign_cd(self):
        payload = automatic_payload()
        first, report = compile_payload(payload)
        payload["materials"]["body_stock"]["density"] *= 2
        changed, other = compile_payload(payload)
        self.assertNotEqual(first.rocket.mass, changed.rocket.mass)
        self.assertEqual(first.rocket.automatic_drag, changed.rocket.automatic_drag)
        self.assertEqual(report["aerodynamics"], other["aerodynamics"])
        self.assertAlmostEqual(
            report["aerodynamics"]["reference_area_m2"], math.pi * 0.025**2
        )

    def test_body_segmentation_preserves_boundary_layer_length(self):
        payload = automatic_payload()
        first, _ = compile_payload(payload)
        tube = payload["components"][0]
        tube["length"] = 0.3
        second = copy.deepcopy(tube)
        second.update(id="tube2", position=0.3)
        payload["components"].append(second)
        split, _ = compile_payload(payload)
        a = drag_coefficients(first.rocket.automatic_drag, 0.3, 3e5)
        b = drag_coefficients(split.rocket.automatic_drag, 0.3, 3e5)
        self.assertAlmostEqual(a.total_off, b.total_off, places=12)

    def test_surface_roughness_semantics_and_supported_geometry(self):
        payload = automatic_payload()
        base, _ = compile_payload(payload)
        payload["components"][0]["surface_finish"] = {
            "name": "Measured",
            "roughness_m": 0.0001,
            "roughness_type": "equivalent_sand_grain",
        }
        rough, _ = compile_payload(payload)
        self.assertGreater(
            drag_coefficients(rough.rocket.automatic_drag, 0.5, 1e7).total_off,
            drag_coefficients(base.rocket.automatic_drag, 0.5, 1e7).total_off,
        )
        payload["components"][0]["surface_finish"]["roughness_type"] = "ra"
        with self.assertRaisesRegex(ValueError, "Ra/legacy"):
            compile_payload(payload)
        cases = []
        for key, value in (("position", 0.01), ("outer_radius", 0.03)):
            invalid = automatic_payload()
            invalid["components"][0][key] = value
            cases.append(invalid)
        for key, value in (
            ("cant_angle", 1),
            ("position", 0.01),
            ("rocket_radius", 0.03),
        ):
            invalid = automatic_payload()
            invalid["components"][2]["surface"][key] = value
            cases.append(invalid)
        invalid = automatic_payload()
        invalid["motor_position"] = -0.01
        cases.append(invalid)
        invalid = automatic_payload()
        invalid["motor"]["nozzle_radius"] = 0.03
        cases.append(invalid)
        for invalid in cases:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                compile_payload(invalid)
        elliptical = automatic_payload()
        fin = elliptical["components"][2]["surface"]
        fin["surface_type"] = "elliptical_fins"
        for key in ("tip_chord", "sweep_length"):
            fin.pop(key)
        self.assertIsNotNone(compile_payload(elliptical)[0].rocket.automatic_drag)

    def tailed(self, bottom, length=0.05):
        """The example on a boattail that ends at the original base station."""
        payload = automatic_payload()
        payload["motor"] = None
        for part in payload["components"]:
            (part.get("surface") or part)["position"] += length
        payload["components"].append(
            {
                "component_type": "surface",
                "id": "boattail",
                "name": "Boattail",
                "material": payload["components"][0]["material"],
                "thickness": 0.001,
                "surface_finish": payload["components"][0].get("surface_finish"),
                "surface": {
                    "surface_type": "tail",
                    "position": length,
                    "length": length,
                    "top_radius": 0.025,
                    "bottom_radius": bottom,
                    "rocket_radius": 0.025,
                },
            }
        )
        return payload

    def test_boattail_scales_base_drag_and_steep_cones_count_as_base(self):
        # Without fins the body terms alone form the TR-11 forebody drag.
        payload = self.tailed(0.018)
        payload["components"] = [
            c
            for c in payload["components"]
            if c.get("surface", {}).get("surface_type") != "trapezoidal_fins"
        ]
        config, _ = compile_payload(payload)
        geometry = config.rocket.automatic_drag
        self.assertAlmostEqual(geometry.base_radius_m, 0.018)
        self.assertEqual(geometry.shoulder_cd, 0)
        values = drag_coefficients(geometry, 0.3, 1e6)
        self.assertAlmostEqual(
            values.base_off,
            0.029 / math.sqrt(values.skin_friction + values.form) * (18 / 25) ** 3,
        )
        slant = math.hypot(0.05, 0.007)
        area = next(
            s.wetted_area_m2 for s in geometry.surfaces if s.component_id == "boattail"
        )
        self.assertAlmostEqual(area, math.pi * 0.043 * slant)
        # 7 mm over 30 mm is 13°: treated as fully separated, never as a benefit.
        steep, _ = compile_payload(self.tailed(0.018, length=0.03))
        self.assertIsNone(steep.rocket.automatic_drag.base_radius_m)
        payload = self.tailed(0.018)
        payload["automatic_drag"]["model"] = "compressible_v1"
        with self.assertRaisesRegex(ValueError, "constant body diameter"):
            compile_payload(payload)
        payload = self.tailed(0.018)
        payload["motor"] = design_payload()["motor"]
        payload["motor"]["nozzle_radius"] = 0.02
        with self.assertRaises(ValueError):
            compile_payload(payload)

    def test_boattail_estimate_matches_naca_free_flight_totals(self):
        """NACA RM L53I01 Figs. 3-4: total Cd near Mach 0.9, where it is still flat."""
        # afterbody length/diameter, base/maximum radius, half-angle, measured Cd
        for fineness, ratio, half_angle, measured in (
            (1.78, 1.0, 0.0, 0.250),
            (1.78, 0.7, 4.8, 0.167),
            (1.78, 0.438, 9.0, 0.137),
            (5.0, 1.0, 0.0, 0.277),
            (5.0, 0.7, 1.7, 0.205),
            (5.0, 0.438, 3.2, 0.155),
        ):
            radius, nose, aft = 0.01905, 7.13, fineness
            length = (nose + aft) * 2 * radius
            steps = [i / 200 for i in range(201)]
            line = [(nose * 2 * radius * s, radius * (2 * s - s * s)) for s in steps]
            line.append((length, radius * ratio))
            wetted = sum(
                math.pi * (r0 + r1) * math.hypot(x1 - x0, r1 - r0)
                for (x0, r0), (x1, r1) in zip(line, line[1:], strict=False)
            )
            slope = math.degrees(math.atan((1 - ratio) / (2 * aft)))
            self.assertAlmostEqual(slope, half_angle, delta=0.1)
            total = nose + aft
            chord, span = 0.04572, 0.04572
            geometry = DragGeometry(
                reference_radius_m=radius,
                body_length_m=length,
                base_radius_m=radius * ratio,
                surfaces=[
                    DragSurface(
                        component_id="body",
                        kind="body",
                        length_m=length,
                        wetted_area_m2=wetted,
                        form_factor=1 + 60 / total**3 + 0.0025 * aft,
                    ),
                    DragSurface(
                        component_id="fins",
                        kind="fin",
                        length_m=chord,
                        wetted_area_m2=6 * chord * span,
                        form_factor=1.0,
                    ),
                ],
            )
            reynolds = 1.225 * 0.7 * 340.3 * 2 * radius / 1.789e-5
            cd = drag_coefficients(geometry, 0.7, reynolds).total_off
            with self.subTest(fineness=fineness, ratio=ratio):
                self.assertAlmostEqual(cd, measured, delta=0.018)

    def test_detailed_subsonic_terms_match_hand_calculation(self):
        payload = automatic_payload()
        legacy = compile_payload(payload)[0].rocket.automatic_drag
        payload["automatic_drag"] = {
            "model": "subsonic_v2",
            "launch_guide": {
                "kind": "rail_button",
                "count": 2,
                "diameter_m": 0.01,
                "height_m": 0.008,
            },
        }
        smooth = {"name": "smooth", "roughness_m": 0}
        for part in payload["components"][:3]:
            part["surface_finish"] = {
                **smooth,
                "roughness_type": "equivalent_sand_grain",
            }
        area = math.pi * 0.025**2
        blunt = 4 * 0.002 * 0.08 / area
        for section, edge in (
            ("square", 0.7568),
            ("rounded", 0.3568),
            ("airfoil", 0.0),
        ):
            payload["components"][2]["fin_section"] = section
            geometry = compile_payload(payload)[0].rocket.automatic_drag
            old = drag_coefficients(legacy, 0.3, 3e5)
            new = drag_coefficients(geometry, 0.3, 3e5)
            blunt_face = 1 + 0.3**2 / 4 + 0.3**4 / 40
            fin = next(s for s in geometry.surfaces if s.kind == "fin")
            cf = skin_friction(3e5 * fin.length_m / 0.05, fin.length_m, 0)
            streamlined = cf * fin.wetted_area_m2 / area * fin.form_factor
            covered = 0.12 * 0.025 / ((0.12 + 0.05) / 2 * 0.08)
            with self.subTest(section=section):
                self.assertAlmostEqual(new.fin_pressure, edge * blunt * blunt_face)
                self.assertAlmostEqual(
                    new.interference, (streamlined + new.fin_pressure) * covered
                )
                self.assertAlmostEqual(
                    new.launch_guide, 0.8 * 2 * 0.01 * 0.008 / area * blunt_face
                )
                self.assertAlmostEqual(
                    new.total_off,
                    old.total_off
                    + new.fin_pressure
                    + new.interference
                    + new.launch_guide,
                )

    def test_detailed_model_defaults_and_rejects_misplaced_inputs(self):
        payload = automatic_payload()
        saved = SimulationConfig.model_validate(
            compile_payload(payload)[0].model_dump()
        ).model_dump_json()
        for key in ("edge_cd", "covered_ratio", "launch_guide"):
            self.assertNotIn(key, saved)
        payload["automatic_drag"] = {"model": "subsonic_v2"}
        config, report = compile_payload(payload)
        for surface in config.rocket.automatic_drag.surfaces:
            self.assertEqual(surface.roughness_m, 20e-6)
        notes = " ".join(report["aerodynamics"]["notes"])
        self.assertIn("20 um", notes)
        self.assertIn("Launch guides are not entered", notes)
        encoded = config.model_dump_json()
        self.assertEqual(
            encoded, SimulationConfig.model_validate_json(encoded).model_dump_json()
        )
        lug = {"kind": "launch_lug", "count": 1, "diameter_m": 0.005}
        for drag in (
            {"model": "subsonic_v1", "launch_guide": lug},
            {"model": "subsonic_v2", "launch_guide": {**lug, "height_m": 0.01}},
            {"model": "subsonic_v2", "launch_guide": {**lug, "kind": "rail_button"}},
        ):
            payload["automatic_drag"] = drag
            with self.subTest(drag=drag), self.assertRaises(ValidationError):
                compile_payload(payload)

    def test_detailed_model_is_closer_to_published_flights(self):
        """Independent of the constants: tracked altitudes and team altimeters."""
        from scripts.validate_subsonic_drag import alpha_flights, team_flights

        rows = [r for r in alpha_flights() if r["ks_um"] == 20]
        error = {
            model: math.sqrt(
                sum(r[f"{model}_error_percent"] ** 2 for r in rows) / len(rows)
            )
            for model in ("subsonic_v1", "subsonic_v2")
        }
        self.assertGreater(error["subsonic_v1"], 30)
        self.assertLess(error["subsonic_v2"], 17)
        teams, check = team_flights()
        # RocketPy's own six-degree-of-freedom result for the same constant Cd.
        self.assertAlmostEqual(check["Bella Lui, Cd 0.43"], 460.5, delta=3)
        for row in teams:
            with self.subTest(row=row):
                # Bella Lui is slow and light on drag: both models are within 3%.
                if row["rocket"] == "Bella Lui":
                    self.assertLess(abs(row["subsonic_v2_error_percent"]), 3)
                    continue
                self.assertLess(
                    abs(row["subsonic_v2_error_percent"]),
                    abs(row["subsonic_v1_error_percent"]),
                )

    def test_transonic_wave_factor_matches_slender_body_theory(self):
        from app.transonic_drag import wave_factor

        def haack(c):
            angles = [math.pi * i / 300 for i in range(301)]
            return [
                (
                    (1 - math.cos(a)) / 2,
                    math.sqrt(
                        max(0, a - math.sin(2 * a) / 2 + c * math.sin(a) ** 3) / math.pi
                    ),
                )
                for a in angles
            ]

        # Von Karman is the minimum-drag shape, Cd = (D/L)²; the first two Fourier
        # terms of the Haack family give 1 + 9C²/8.
        self.assertAlmostEqual(wave_factor(haack(0)), 1, delta=0.002)
        self.assertAlmostEqual(wave_factor(haack(1 / 3)), 1.125, delta=0.002)
        flipped = [(-x, r) for x, r in haack(0)]
        self.assertAlmostEqual(wave_factor(flipped), 1, delta=0.002)

    def test_transonic_model_extends_the_subsonic_terms(self):
        payload = automatic_payload()
        payload["components"][2]["fin_section"] = "airfoil"
        payload["automatic_drag"] = {"model": "subsonic_v2"}
        subsonic = compile_payload(payload)[0].rocket.automatic_drag
        payload["automatic_drag"] = {"model": "transonic_v1"}
        config, report = compile_payload(payload)
        geometry = config.rocket.automatic_drag
        encoded = config.model_dump_json()
        self.assertEqual(
            encoded, SimulationConfig.model_validate_json(encoded).model_dump_json()
        )
        self.assertEqual(report["aerodynamics"]["max_mach"], 1.2)
        for mach in (0.05, 0.3, 0.6):
            old = drag_coefficients(subsonic, mach, 1e6)
            new = drag_coefficients(geometry, mach, 1e6)
            with self.subTest(mach=mach):
                self.assertEqual(new.nose_pressure, 0)
                # Lower friction raises the Hoerner base term slightly.
                self.assertAlmostEqual(new.base_off / old.base_off, 1, delta=0.04)
                # Only friction differs: 1/(1 + 0.18 M²) on a rough surface.
                self.assertLessEqual(new.total_off, old.total_off)
                self.assertGreater(new.total_off, old.total_off / (1 + 0.18 * mach**2))
        values = [
            drag_coefficients(geometry, i / 100, 1e6).total_off for i in range(121)
        ]
        steps = [abs(b - a) for a, b in zip(values, values[1:], strict=False)]
        self.assertLess(max(steps), 0.03)
        self.assertGreater(values[105], 1.3 * values[80])
        with self.assertRaisesRegex(ValueError, "Mach 0–1.2"):
            drag_coefficients(geometry, 1.21, 1e6)
        for key, value in (("transonic", None), ("model", "subsonic_v2")):
            broken = json.loads(encoded)
            broken["rocket"]["automatic_drag"][key] = value
            with self.subTest(key=key), self.assertRaises(ValidationError):
                SimulationConfig.model_validate_json(json.dumps(broken))
        nose = payload["components"][1]["surface"]
        nose.pop("haack_c", None)
        nose["kind"] = "elliptical"
        with self.assertRaisesRegex(ValueError, "Haack"):
            compile_payload(payload)

    def test_transonic_model_against_naca_free_flight(self):
        """NACA RM L53I01, six bodies at three Mach numbers; nothing is fitted."""
        from scripts.validate_subsonic_drag import transonic_bodies

        rows = transonic_bodies()
        self.assertEqual(len(rows), 18)
        for row in rows:
            with self.subTest(row=row):
                difference = row["transonic_v1"] - row["measured_cd"]
                self.assertGreater(difference, -0.01)
                # Largest excess: square base at Mach 1.05, 0.446 against 0.380.
                self.assertLess(difference, 0.07)

    def test_flare_adds_shoulder_drag_and_reference_uses_the_largest_radius(self):
        payload = self.tailed(0.03)
        payload["components"][-1]["surface"]["rocket_radius"] = 0.03
        config, _ = compile_payload(payload)
        geometry = config.rocket.automatic_drag
        self.assertEqual(config.rocket.radius, 0.03)
        self.assertIsNone(geometry.base_radius_m)
        # A flare widens toward the tail: Newtonian 2 sin² on the added area.
        angle = math.atan(0.005 / 0.05)
        self.assertAlmostEqual(
            geometry.shoulder_cd, 2 * math.sin(angle) ** 2 * (1 - (25 / 30) ** 2)
        )

    def test_rocketpy_uses_diameter_reynolds_and_rejects_outside_mach_range(self):
        config, _ = compile_payload(automatic_payload())
        encoded = config.model_dump_json()
        restored = SimulationConfig.model_validate_json(encoded)
        self.assertEqual(encoded, restored.model_dump_json())
        rocket, _ = build_simulation(restored)
        geometry = restored.rocket.automatic_drag
        callback = DragFunction(geometry, powered=False)
        for reynolds in (1e5, 3e5, 1e6):
            expected = drag_coefficients(geometry, 0.3, reynolds).total_off
            self.assertAlmostEqual(
                rocket.power_off_drag_7d(0, 0, 0.3, reynolds, 0, 0, 0), expected
            )
        self.assertGreater(
            callback(0, 0, 0.3, 1e5, 0, 0, 0), callback(0, 0, 0.3, 1e6, 0, 0, 0)
        )
        self.assertTrue(math.isfinite(callback(0, 0, 0, 0, 0, 0, 0)))
        for mach in (0.7001, 1, float("nan")):
            with self.subTest(mach=mach), self.assertRaisesRegex(ValueError, "Mach"):
                callback(0, 0, mach, 1e5, 0, 0, 0)
        invalid = restored.model_dump(mode="json")
        invalid["rocket"]["radius"] *= 2
        with self.assertRaises(ValidationError):
            SimulationConfig.model_validate_json(json.dumps(invalid))

    def test_flight_receives_actual_weather_reynolds(self):
        config, _ = compile_payload(automatic_payload())
        rocket, env = build_simulation(config)
        calls = []
        original = rocket.power_off_drag_7d.source

        def record(alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
            calls.append((mach, reynolds))
            return original(
                alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate
            )

        rocket.power_off_drag_7d.set_source(record)
        run_simulation(rocket, env, config.flight)
        mach, reynolds = next((m, r) for m, r in calls if m > 0.02)
        self.assertGreater(reynolds, 0)
        # A different real atmosphere at the same Mach yields a different Re and Cd.
        env.set_atmospheric_model(
            type="custom_atmosphere", pressure=70000, temperature=275
        )
        velocity = mach * env.speed_of_sound(env.elevation)
        dry_re = (
            env.density(env.elevation)
            * velocity
            * 2
            * rocket.radius
            / env.dynamic_viscosity(env.elevation)
        )
        self.assertNotAlmostEqual(reynolds, dry_re, delta=1000)
        geom = config.rocket.automatic_drag
        self.assertNotAlmostEqual(
            drag_coefficients(geom, mach, reynolds).total_off,
            drag_coefficients(geom, mach, dry_re).total_off,
            places=4,
        )

    def test_saved_design_export_spawn_and_replay_rebuild_automatic_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = automatic_payload()
            exported = write_design_file(root / "rocket.uarc", json.dumps(payload))
            imported = read_design_file(exported)
            self.assertEqual(imported["automatic_drag"], payload["automatic_drag"])
            with JobManager(root / "data") as jobs:
                design = RocketDesign.model_validate_json(json.dumps(imported))
                saved = jobs.save_design(design)
                self.assertEqual(
                    jobs.get_saved_design(saved["design_id"])["automatic_drag"],
                    payload["automatic_drag"],
                )
                first = jobs.submit_design(design)["run_id"]
                self.assertEqual(wait_for(jobs, first)["state"], "succeeded")
                frozen = read_json(root / "data" / "runs" / first / "input.json")
                self.assertEqual(
                    frozen["rocket"]["automatic_drag"]["model"], "subsonic_v1"
                )
                self.assertEqual(
                    frozen["rocket"]["angle_of_attack_drag"], "niskanen_v1"
                )
                self.assertEqual(
                    jobs.get_design_report(first)["aerodynamics"]["model"],
                    "subsonic_v1",
                )
                second = jobs.rerun(first)["run_id"]
                self.assertEqual(wait_for(jobs, second)["state"], "succeeded")
                np.testing.assert_allclose(
                    jobs.get_summary(first)["apogee_asl_m"],
                    jobs.get_summary(second)["apogee_asl_m"],
                    rtol=1e-10,
                )
                fast = automatic_payload()
                fast["flight"]["initial_solution"] = [
                    0,
                    0,
                    0,
                    130,
                    0,
                    0,
                    300,
                    1,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                ]
                fast["flight"]["max_time"] = 1
                failure = jobs.submit_design(
                    RocketDesign.model_validate_json(json.dumps(fast))
                )["run_id"]
                record = wait_for(jobs, failure)
                self.assertEqual(record["state"], "failed")
                self.assertIn("Mach", record["error"])


if __name__ == "__main__":
    unittest.main()
