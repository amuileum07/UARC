"""End-to-end component, CFD increment and measured dispersion checks."""

import importlib.util
import io
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.bridge import DesktopBridge
from app.design import compile_design, parts_report
from app.design_files import validate_design_file
from app.importers.measurements import read_component_drag, read_measurements
from app.importers.step import add_step
from app.importers.stl import add_stl, read_stl
from app.schemas import DesignPreview, MonteCarloConfig, SimulationConfig
from app.schemas.aerodynamics import AutomaticDrag
from app.simulation.engine import build_simulation, run_simulation, summarize_flight
from app.simulation.monte_carlo import sample_inputs
from scripts.su2_drag_table import combine

ROOT = Path(__file__).resolve().parents[2] / "examples"
BLOCK = ROOT / "sample-block-mm.stl"
DRAG = ROOT / "synthetic-drag.csv"
READINGS = ROOT / "synthetic-measurements.csv"


class DesignInputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.design = validate_design_file((ROOT / "design.json").read_bytes())

    def block(self):
        part = add_stl(self.design, BLOCK, "mm", "body_stock")
        part.position = 0.4
        self.design.components.append(part)
        return part

    def test_box_integrals_and_rotations(self):
        initial, _ = compile_design(self.design)
        part = self.block()
        config, report = compile_design(self.design)
        box = report["components"][-1]
        self.assertAlmostEqual(box["cad_volume_m3"], 0.02 * 0.01 * 0.03)
        self.assertAlmostEqual(config.rocket.mass - initial.rocket.mass, 0.0072)
        self.assertEqual(config.rocket.radius, initial.rocket.radius)
        np.testing.assert_allclose(box["cad_centroid_m"], [0.01, 0.005, 0.015])
        expected = [6e-7, 7.8e-7, 3e-7, 0, 0, 0]
        np.testing.assert_allclose(box["inertia_kg_m2"], expected, atol=1e-18)
        part.rotation_deg = (90, 0, 0)
        _, report = compile_design(self.design)
        x = report["components"][-1]
        self.assertAlmostEqual(x["outline_z_radius_m"][0][0], 0.395)
        np.testing.assert_allclose(
            x["inertia_kg_m2"], [6e-7, 3e-7, 7.8e-7, 0, 0, 0], atol=1e-18
        )
        part.rotation_deg = (0, 0, 45)
        part.mass_override = 0.0144
        _, r = compile_design(self.design)
        self.assertAlmostEqual(r["components"][-1]["inertia_kg_m2"][3], -1.8e-7)
        self.assertEqual(r["components"][-1]["mass_source"], "measured")

    def test_step_group_uses_shared_origin_and_parallel_axis_terms(self):
        part = self.block()
        first = part.solid
        first.step_index = 1
        second = first.model_copy(deep=True)
        second.step_index = 2
        second.vertices_m = [(x + 0.03, y, z) for x, y, z in first.vertices_m]
        part.other_solids = [second]
        _, report = compile_design(validate_design_file(self.design.model_dump_json()))
        props = report["components"][-1]
        np.testing.assert_allclose(props["cad_centroid_m"], [0.025, 0.005, 0.015])
        self.assertAlmostEqual(props["mass_kg"], 0.0144)
        self.assertAlmostEqual(
            props["inertia_kg_m2"][1], 2 * (7.8e-7 + 0.0072 * 0.015**2)
        )
        second.step_index = 1
        with self.assertRaises(ValueError):
            validate_design_file(self.design.model_dump_json())

    @unittest.skipUnless(importlib.util.find_spec("OCP"), "optional STEP reader")
    def test_step_conversion_with_single_and_multiple_real_solids(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.gp import gp_Pnt
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

        source = STEPControl_Writer()
        for x in (0, 30):
            shape = BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 20.0, 10.0, 30.0).Shape()
            source.Transfer(shape, STEPControl_AsIs)
        buffer = io.BytesIO()
        source.WriteStream(buffer)
        path = self.root / "조립체.stp"
        path.write_bytes(buffer.getvalue())
        with patch.object(DesktopBridge, "_choose_input", return_value=path):
            bridge = DesktopBridge(library_dir=self.root)
            group = bridge.import_step_part(
                self.design.model_dump_json(), "body_stock", 0
            )
            self.assertEqual(len(group["other_solids"]), 1)
            self.assertAlmostEqual(group["solid"]["step_volume_m3"], 6e-6)
        item = add_step(self.design, path, "body_stock", 2)
        self.assertEqual(item.solid.step_index, 2)
        self.assertFalse(item.other_solids)
        self.design.components.append(item)
        _, report = compile_design(self.design)
        self.assertAlmostEqual(report["components"][-1]["mass_kg"], 0.0072)
        with self.assertRaises(ValueError):
            add_step(self.design, path, "body_stock", 3)

    def test_cad_part_alone_has_a_preview_but_no_flight(self):
        self.design.components = [self.block()]
        bridge = DesktopBridge(library_dir=self.root)
        preview = bridge.preview_design(self.design.model_dump_json())
        DesignPreview.model_validate_json(json.dumps(preview))
        self.assertIsNone(preview["simulation"])
        self.assertIsNone(preview["stability"])
        report = preview["mass_properties"]
        self.assertAlmostEqual(report["effective"]["mass_kg"], 0.0072)
        self.assertEqual(len(report["components"][0]["cad_centroid_m"]), 3)
        self.assertFalse(
            bridge.check_assembly(self.design.model_dump_json())["interferences"]
        )
        with self.assertRaises(ValueError):
            compile_design(self.design)

    def test_imported_part_starts_at_the_rear_of_the_airframe(self):
        def rear(design):
            part = add_stl(design, BLOCK, "mm", "body_stock")
            design = design.model_copy(update={"components": [part]})
            outline = parts_report(design)["components"][0]["outline_z_radius_m"]
            return min(z for z, _ in outline)

        tube = self.design.components[0]
        tube.position = -0.25
        self.design.components = [tube]
        self.assertAlmostEqual(rear(self.design), -0.25)
        self.design.components = []
        self.assertAlmostEqual(rear(self.design), 0)

    def test_zero_length_sides_at_a_cone_tip_are_dropped(self):
        box = read_stl(BLOCK, "mm")
        a, b, c = box.faces[0]
        raw = b"tip".ljust(80, b" ") + struct.pack("<I", len(box.faces) + 2)
        for face in [*box.faces, (a, a, b), (c, c, c)]:
            points = [v for j in face for v in box.vertices_m[j]]
            raw += struct.pack("<12x9f2x", *points)
        path = self.root / "tip.stl"
        path.write_bytes(raw)
        self.assertEqual(read_stl(path, "m").faces, box.faces)
        add_stl(self.design, path, "m", "body_stock")

    def test_binary_stl_with_solid_header_and_reversed_winding(self):
        box = read_stl(BLOCK, "mm")
        raw = b"solid".ljust(80, b" ") + struct.pack("<I", len(box.faces))
        for face in box.faces:
            pts = [v for j in reversed(face) for v in box.vertices_m[j]]
            raw += struct.pack("<12x9f2x", *pts)
        path = self.root / "model.stl"
        path.write_bytes(raw)
        part = add_stl(self.design, path, "m", "body_stock")
        self.design.components.append(part)
        path.unlink()
        d = validate_design_file(self.design.model_dump_json())
        _, report = compile_design(d)
        self.assertAlmostEqual(report["components"][-1]["mass_kg"], 0.0072)
        self.assertEqual(part.solid.source_unit, "m")

    def test_mesh_guards_also_apply_to_saved_designs(self):
        part = self.block()
        faces = part.solid.faces.copy()
        for bad in (
            faces[:-1],
            faces + faces[:1],
            [(-1, 1, 2), *faces[1:]],
            [(0, 0, 0), *faces[1:]],
        ):
            part.solid.faces = bad
            with self.assertRaises(ValueError):
                validate_design_file(self.design.model_dump_json())
        with self.assertRaises(ValueError):
            read_stl(BLOCK, "bad")
        invalid = self.root / "broken.stl"
        invalid.write_bytes(BLOCK.read_bytes()[:-40])
        with self.assertRaises(ValueError):
            read_stl(invalid, "mm")
        with_curve_file = self.design.model_copy(deep=True)
        with_curve_file.motor.thrust_source = "thrust.csv"
        imported = add_stl(with_curve_file, BLOCK, "mm", "body_stock")
        self.assertEqual(imported.solid.filename, BLOCK.name)
        with self.assertRaises(ValueError):
            add_stl(with_curve_file, invalid, "mm", "body_stock")

    def test_cfd_on_both_drag_modes_and_power_off_only(self):
        increment = read_component_drag(DRAG)
        self.design.component_drag = [increment]
        for mode in (None, AutomaticDrag()):
            self.design.automatic_drag = mode
            for phase in ("power_off", "both"):
                increment.phase = phase
                cfg, report = compile_design(self.design)
                clean = cfg.model_copy(deep=True)
                clean.rocket.component_drag = []
                base, _ = build_simulation(clean)
                restored = SimulationConfig.model_validate_json(cfg.model_dump_json())
                rocket, _ = build_simulation(restored)
                scale = 0.002 / (math.pi * cfg.rocket.radius**2)
                for alpha, mach, diff in [
                    (0, 0, 0.02),
                    (0, 0.05, 0.02),
                    (0, 0.175, 0.025),
                    (math.radians(17), 0.175, 0.025),
                    (0, 0.3, 0.03),
                ]:
                    args = (alpha, 0, mach, 2e5, 0, 0, 0)
                    self.assertAlmostEqual(
                        rocket.power_off_drag_7d(*args) - base.power_off_drag_7d(*args),
                        diff * scale,
                    )
                    self.assertAlmostEqual(
                        rocket.power_on_drag_7d(*args) - base.power_on_drag_7d(*args),
                        diff * scale if phase == "both" else 0,
                    )
                if mode:
                    pt = report["aerodynamics"]["samples"][1]
                    args = (0, 0, pt["mach"], pt["reynolds_diameter"], 0, 0, 0)
                    self.assertAlmostEqual(
                        rocket.power_off_drag_7d(*args), pt["total_off"]
                    )
                    self.assertAlmostEqual(
                        rocket.power_on_drag_7d(*args), pt["total_on"]
                    )
                else:
                    with self.assertRaisesRegex(ValueError, "table limit"):
                        rocket.power_off_drag_7d(0, 0, 3.01, 2e5, 0, 0, 0)

    def test_history_window_and_csv_guards(self):
        base = self.root / "base.csv"
        changed = self.root / "modified.csv"
        output = self.root / "result.csv"
        base.write_text('"Iter",  "CD" \n0,3\n1,0.4\n2,0.42\n')
        changed.write_text("Iter,CD\n0,4\n1,0.5\n2,0.52\n")
        cases = [(0.5, base, changed), (0.1, base, changed)]
        combine(cases, 0.01, 2, output)
        result = read_component_drag(output)
        np.testing.assert_allclose(result.mach_delta_cd, [[0.1, 0.1], [0.5, 0.1]])
        with self.assertRaises(FileExistsError):
            combine(cases, 0.01, 2, output)
        for bad in ("1,1,1,0.02", "0.3,1,0.9,0.01", "0.1,1,2,0.01", "NaN,1,2,0.01"):
            changed.write_text(
                "mach,cd_base,cd_modified,reference_area_m2\n0.1,1,2,0.01\n" + bad
            )
            with self.assertRaises(ValueError):
                read_component_drag(changed)

    def test_measured_variation_and_round_trip(self):
        estimate = read_measurements(READINGS)
        self.assertEqual(estimate.observations, 3)
        d = estimate.dispersion
        np.testing.assert_allclose(
            [d.wind_east_std_m_s, d.wind_north_std_m_s, d.mass_std_pct, d.drag_std_pct],
            [0.5, 0.25, 2, 5],
        )
        mc = MonteCarloConfig(
            samples=3, seed=11, measurements=estimate, **d.model_dump()
        )
        self.design.flight.monte_carlo = mc
        restored = validate_design_file(self.design.model_dump_json())
        self.assertEqual(
            list(sample_inputs(mc)), list(sample_inputs(restored.flight.monte_carlo))
        )
        for row in ("0,0,0,0.4", "0,0,1,nan", "1,2,3"):
            file = self.root / "measurements.csv"
            file.write_text(
                "wind_east_m_s,wind_north_m_s,airframe_mass_kg,cd\n0,0,1,0.5\n" + row
            )
            with self.assertRaises(ValueError):
                read_measurements(file)

    def test_desktop_import_and_actual_trajectory(self):
        bridge = DesktopBridge(library_dir=self.root)
        payload = self.design.model_dump_json()
        with patch.object(
            DesktopBridge, "_choose_input", side_effect=[None, BLOCK, DRAG, READINGS]
        ):
            self.assertIsNone(bridge.import_cad_part(payload, "mm", "body_stock"))
            data = json.loads(payload)
            data["components"].append(
                bridge.import_cad_part(payload, "mm", "body_stock")
            )
            data["component_drag"] = [bridge.import_component_drag()]
            self.assertEqual(bridge.import_measurements()["observations"], 3)
        stored = json.dumps(data)
        self.assertNotIn(str(self.root), stored)
        preview = bridge.preview_design(stored)
        self.assertAlmostEqual(
            preview["mass_properties"]["components"][-1]["mass_kg"], 0.0072
        )
        d = validate_design_file(stored)
        heights = []
        for terms in (d.component_drag, []):
            d.component_drag = terms
            cfg, _ = compile_design(d)
            rocket, env = build_simulation(cfg)
            result = summarize_flight(run_simulation(rocket, env, cfg.flight))
            self.assertTrue(result["landed"])
            heights.append(result["apogee_agl_m"])
        self.assertLess(heights[0], heights[1])
