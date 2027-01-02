"""Whole-airframe recognition, portable design and flight regressions."""

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.bridge import DesktopBridge
from app.design import compile_design
from app.design_files import validate_design_file
from app.importers.airframe import Mesh, _axis, _body
from app.importers.step_rocket import import_step_rocket
from app.schemas import JointConfig, RocketDesign
from app.schemas.design import StepRocketImport
from app.simulation.engine import build_simulation, run_simulation, summarize_flight
from app.su2 import exterior
from scripts.create_step_example import sample_step

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


class PortableStepRocketTests(unittest.TestCase):
    def test_saved_example_matches_native_flight_and_recomputes_on_edit(self):
        design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
        self.assertEqual(
            design.step_airframe.sha256,
            hashlib.sha256((EXAMPLES / "rocket.step").read_bytes()).hexdigest(),
        )
        cfg, report = compile_design(design)
        rocket, environment = build_simulation(cfg)
        aero = report["aerodynamics"]
        self.assertEqual(aero["max_mach"], 3)
        for sample in aero["samples"]:
            mach = sample["mach"]
            self.assertAlmostEqual(sample["cp_m"], rocket.cp_position(mach))
            self.assertAlmostEqual(
                sample["lift_slope_per_rad"], rocket.total_lift_coeff_der(mach)
            )
        flight = summarize_flight(run_simulation(rocket, environment, cfg.flight))
        self.assertTrue(flight["landed"])
        self.assertEqual(len(flight["parachute_events"]), 1)
        self.assertGreater(flight["apogee_agl_m"], 50)
        blade = next(c for c in design.components if c.id == "fins-1")
        blade.surface.span *= 0.85
        _, updated = compile_design(design)
        for key in ("cp_m", "lift_slope_per_rad", "total_off"):
            self.assertNotAlmostEqual(
                updated["aerodynamics"]["samples"][1][key], aero["samples"][1][key]
            )

    def test_body_gaps_or_missing_axis_are_not_filled(self):
        with self.assertRaisesRegex(ValueError, "원통면"):
            _axis([])
        # The second cylinder runs toward the tail; both must still be sorted.
        _, axis, sections = _axis(
            [
                [1, [0, 0, 0], [0, 0, 0.28], 0.025, 6.28],
                [2, [0, 0, 0.6], [0, 0, 0.3], 0.025, 6.28],
            ]
        )
        angle = np.arange(48) * 2 * np.pi / 48
        ring = 0.025 * np.column_stack((np.cos(angle), np.sin(angle)))
        k = np.arange(48)
        wall = np.concatenate(
            (
                np.column_stack((k, (k + 1) % 48, k + 48)),
                np.column_stack(((k + 1) % 48, (k + 1) % 48 + 48, k + 48)),
            )
        )
        meshes = [
            Mesh(
                number,
                np.column_stack((np.tile(ring, (2, 1)), np.repeat([lo, hi], 48))),
                wall,
            )
            for lo, hi, number, _ in sections
        ]
        self.assertEqual(abs(axis[2]), 1)
        with self.assertRaisesRegex(ValueError, "간격"):
            _body(meshes, sections)

    def test_cancel_does_not_read_step(self):
        bridge = DesktopBridge()
        payload = (EXAMPLES / "design.json").read_text(encoding="utf-8")
        with (
            patch.object(DesktopBridge, "_choose_input", return_value=None),
            patch("app.importers.step_rocket.read_step") as worker,
        ):
            self.assertIsNone(bridge.import_step_rocket(payload))
            worker.assert_not_called()
        self.assertEqual(bridge.get_result_schema("step_rocket")["type"], "object")


@unittest.skipUnless(importlib.util.find_spec("OCP"), "optional STEP reader")
class StepRocketTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.template = validate_design_file((EXAMPLES / "design.json").read_bytes())

    def convert(self, **options):
        path = self.root / "임의 이름.stp"
        path.write_bytes(sample_step(**options))
        return import_step_rocket(self.template, path)

    def test_whole_assembly_through_desktop_bridge(self):
        path = EXAMPLES / "rocket.step"
        self.template.overrides.mass = 12
        self.template.motor_position = 0.07
        before = self.template.model_dump_json()
        with patch.object(DesktopBridge, "_choose_input", return_value=path):
            data = DesktopBridge(library_dir=self.root).import_step_rocket(before)
        result = StepRocketImport.model_validate_json(json.dumps(data))
        self.assertEqual(before, self.template.model_dump_json())
        d = validate_design_file(result.design.model_dump_json())
        self.assertEqual(d.motor, self.template.motor)
        self.assertEqual(d.environment, self.template.environment)
        self.assertEqual(d.flight, self.template.flight)
        self.assertEqual(d.motor_position, 0)
        self.assertIsNone(d.overrides.mass)
        components = {c.id: c for c in d.components}
        self.assertEqual(
            set(components), {"body-1", "fins-1", "nose", "payload", "recovery"}
        )
        self.assertNotIn("vertices_m", d.model_dump_json())
        self.assertEqual(len(d.step_airframe.component_solids["fins-1"]), 4)
        tube = components["body-1"]
        self.assertAlmostEqual(tube.outer_radius, 0.025)
        self.assertAlmostEqual(tube.length, 0.6)
        self.assertAlmostEqual(tube.thickness, 0.001)
        nose = components["nose"]
        self.assertEqual(nose.surface.kind, "conical")
        self.assertAlmostEqual(nose.surface.length, 0.2, places=5)
        self.assertAlmostEqual(nose.thickness, 0.001, places=5)
        self.assertLess(d.step_airframe.nose_error_fraction, 0.0001)
        fins = components["fins-1"]
        self.assertEqual(fins.material, "fin_stock")
        self.assertEqual(fins.surface.n, 4)
        self.assertAlmostEqual(fins.thickness, 0.002)
        self.assertAlmostEqual(fins.surface.span, 0.065)
        self.assertAlmostEqual(fins.surface.root_chord, 0.12)
        self.assertAlmostEqual(fins.surface.tip_chord, 0.06)
        self.assertAlmostEqual(fins.surface.sweep_length, 0.03)
        self.assertAlmostEqual(fins.surface.position, 0.14)
        sample = result.mass_properties.aerodynamics.samples[1]
        self.assertAlmostEqual(sample.mach, 0.3)
        self.assertAlmostEqual(sample.cp_m, 0.16734, places=4)
        self.assertGreater(sample.total_off, sample.total_on)

    def test_a_new_design_can_start_from_a_step_file(self):
        new = DesktopBridge().get_new_design()
        self.template = RocketDesign.model_validate_json(json.dumps(new))
        design = self.convert().design
        self.assertTrue(design.has_airframe)
        self.assertIsNone(design.motor)
        self.template.materials = {}
        with self.assertRaisesRegex(ValueError, "재질"):
            self.convert()

    def test_rotated_split_tubes_exclude_payload(self):
        result = self.convert(count=3, rotated=True, split=True, internal=True)
        d = result.design
        self.assertEqual(len(d.step_airframe.excluded_solids), 1)
        np.testing.assert_allclose(
            d.step_airframe.origin_m, [-0.31, 0.19, 0.051], atol=1e-6
        )
        tubes = [c for c in d.components if c.component_type == "body_tube"]
        self.assertEqual(len(tubes), 2)
        self.assertAlmostEqual(tubes[1].position, 0.3)
        self.assertAlmostEqual(tubes[1].length, 0.3)
        self.assertEqual(d.components[-1].surface.n, 3)
        self.assertAlmostEqual(d.components[-1].surface.position, 0.14, places=5)

    def test_fused_has_one_source_but_distinct_surfaces(self):
        d = self.convert(fused=True, rotated=True).design
        self.assertEqual(
            d.step_airframe.component_solids,
            {"body-1": [1], "nose": [1], "fins-1": [1]},
        )
        self.assertEqual(d.components[-1].surface.n, 4)
        self.assertAlmostEqual(d.components[-1].surface.span, 0.065, places=5)

    def test_elliptical_fins_and_solid_body_stop_at_mach_1_2_without_an_invented_motor(
        self,
    ):
        self.template.motor = None
        result = self.convert(ellipse=True, hollow=False)
        self.assertIsNone(result.design.motor)
        self.assertEqual(
            result.design.components[-1].surface.surface_type, "elliptical_fins"
        )
        self.assertEqual(result.mass_properties.aerodynamics.max_mach, 1.2)
        self.assertAlmostEqual(result.design.components[-2].thickness, 0.025)
        self.assertTrue(any("1.2" in n for n in result.design.step_airframe.notes))

    def test_nose_without_a_wave_drag_estimate_falls_back_to_subsonic(self):
        with patch("app.transonic_drag.SMOOTH_NOSES", ()):
            result = self.convert(ogive=True)
        self.assertEqual(result.mass_properties.aerodynamics.model, "subsonic_v2")
        self.assertTrue(any("0.7" in n for n in result.design.step_airframe.notes))

    def test_dense_curved_nose_uses_bounded_remeshing(self):
        result = self.convert(ogive=True)
        self.assertEqual(result.design.components[-2].surface.kind, "ogive")
        self.assertLess(result.design.step_airframe.nose_error_fraction, 0.002)
        self.assertEqual(result.mass_properties.aerodynamics.max_mach, 1.2)

    def test_beveled_and_wedge_fin_sections_are_recognized_from_step(self):
        square = self.convert(fin_section="square")
        self.assertIsNone(square.design.components[-1].fin_section)

        wedge = self.convert(fin_section="double_wedge")
        wedge_fin = wedge.design.components[-1]
        self.assertEqual(wedge_fin.fin_section, "double_wedge")
        self.assertAlmostEqual(wedge_fin.thickness, 0.002, places=4)
        self.assertTrue(
            any("대칭 이중 쐐기" in n for n in wedge.design.step_airframe.notes)
        )

        hex_fused = self.convert(fin_section="hexagonal", fused=True)
        hex_fin = hex_fused.design.components[-1]
        self.assertEqual(hex_fin.fin_section, "hexagonal")
        self.assertTrue(
            any("대칭 육각 베벨" in n for n in hex_fused.design.step_airframe.notes)
        )

    def test_transition_and_boattail_become_tail_surfaces(self):
        joined = JointConfig(component_id="payload", target_id="body")
        kept = JointConfig(component_id="recovery", target_id="payload")
        self.template.joints = [joined, kept]
        result = self.convert(boattail=True, transition=True, rotated=True)
        d = result.design
        parts = {c.id: c for c in d.components}
        # Dimensions of the generated solids, base of the boattail at z = 0.
        for name, position, top, bottom in [
            ("boattail", 0.05, 0.025, 0.018),
            ("transition-1", 0.7, 0.032, 0.025),
        ]:
            with self.subTest(name=name):
                surface = parts[name].surface
                self.assertEqual(surface.surface_type, "tail")
                self.assertAlmostEqual(surface.position, position, places=6)
                self.assertAlmostEqual(surface.length, 0.05, places=6)
                self.assertAlmostEqual(surface.top_radius, top, places=6)
                self.assertAlmostEqual(surface.bottom_radius, bottom, places=6)
                self.assertAlmostEqual(parts[name].thickness, 0.001, places=5)
        tubes = [c for c in d.components if c.component_type == "body_tube"]
        np.testing.assert_allclose(
            [(t.position, t.length, t.outer_radius) for t in tubes],
            [(0.05, 0.6, 0.025), (0.7, 0.2, 0.032)],
            atol=1e-6,
        )
        self.assertAlmostEqual(parts["nose"].surface.base_radius, 0.032)
        self.assertAlmostEqual(parts["fins-1"].surface.rocket_radius, 0.025)
        self.assertEqual(result.mass_properties.aerodynamics.model, "transonic_v1")
        self.assertTrue(any("1.2" in n for n in d.step_airframe.notes))
        self.assertTrue(any("0.01% 미만" in n for n in d.step_airframe.notes))
        # The body tube was replaced, so only the independent joint survives.
        self.assertEqual(d.joints, [kept])
        self.assertEqual(
            validate_design_file(d.model_dump_json()).model_dump(), d.model_dump()
        )
        # The SU2 mesher follows both cones, fore to aft from the nose tip.
        shape = exterior(d)
        self.assertAlmostEqual(shape["fin_radius"], 0.025, places=6)
        nose_end = shape["nose"][-1][0]
        np.testing.assert_allclose(
            shape["body"],
            [
                [nose_end, 0.032],
                [nose_end + 0.2, 0.032],
                [nose_end + 0.25, 0.025],
                [nose_end + 0.85, 0.025],
                [nose_end + 0.9, 0.018],
            ],
            atol=1e-6,
        )

    def test_solid_transition_inside_a_fused_airframe(self):
        fused = self.convert(boattail=True, transition=True, fused=True).design
        ids = {c.id for c in fused.components}
        self.assertLessEqual({"boattail", "transition-1", "fins-1"}, ids)
        self.assertEqual(
            {tuple(v) for v in fused.step_airframe.component_solids.values()}, {(1,)}
        )
        solid = self.convert(transition=True, hollow=False).design
        part = next(c for c in solid.components if c.id == "transition-1")
        self.assertAlmostEqual(part.thickness, 0.032)
        self.assertTrue(any("0.01% 미만" in n for n in solid.step_airframe.notes))

    def test_airfoil_and_compound_bevel_sections_are_measured(self):
        for fused in (False, True):
            with self.subTest(fused=fused):
                result = self.convert(fin_section="airfoil", fused=fused)
                fin = result.design.components[-1]
                self.assertEqual(fin.fin_section, "airfoil")
                x = np.array(fin.fin_profile.stations)
                grid = np.linspace(0.05, 0.95, 19)
                naca = 10 * (
                    0.2969 * np.sqrt(grid)
                    - 0.1260 * grid
                    - 0.3516 * grid**2
                    + 0.2843 * grid**3
                    - 0.1036 * grid**4
                )
                np.testing.assert_allclose(
                    np.interp(grid, x[:, 0], x[:, 1]), naca, atol=0.02
                )
                self.assertEqual(
                    result.mass_properties.aerodynamics.model, "transonic_v1"
                )
        with self.assertRaisesRegex(ValueError, "근사 단면"):
            exterior(result.design)
        self.assertEqual(
            exterior(result.design, "hexagonal")["fin_section"], "hexagonal"
        )
        fin = self.convert(fin_section="beveled").design.components[-1]
        self.assertEqual(fin.fin_section, "beveled")
        np.testing.assert_allclose(
            fin.fin_profile.stations,
            [(0, 0), (0.1, 0.6), (0.3, 1), (0.85, 1), (1, 0.3)],
            atol=0.005,
        )

    def test_spanwise_thickness_taper_is_kept(self):
        fin = self.convert(tip_thickness=1.0).design.components[-1]
        self.assertIsNone(fin.fin_section)
        self.assertAlmostEqual(fin.thickness, 0.0015, places=5)
        self.assertAlmostEqual(fin.fin_profile.tip_ratio, 0.5, places=2)

    def test_partial_and_asymmetric_models_are_rejected(self):
        for options, reason in [
            ({"nose": False}, "노즈콘"),
            ({"skew": True}, "등간격"),
            ({"count": 0}, "핀"),
            ({"step": True}, "단차"),
            ({"fin_section": "one_sided"}, "비대칭"),
        ]:
            with (
                self.subTest(options=options),
                self.assertRaisesRegex(ValueError, reason),
            ):
                self.convert(**options)
