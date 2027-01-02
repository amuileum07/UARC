"""Hermetic and optional live Gmsh/SU2 whole-rocket CFD regressions."""

import hashlib
import importlib.util
import io
import json
import math
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError

from app import cli
from app.bridge import DesktopBridge
from app.design import compile_design
from app.design_files import validate_design_file
from app.schemas import (
    MonteCarloDraw,
    RocketConfig,
    RocketDesign,
    SimulationConfig,
    StepRocketImport,
    Su2Drag,
    Su2Options,
    Su2Sample,
    SurfaceFinishConfig,
)
from app.schemas.aerodynamics import DragSurface
from app.schemas.design import FinProfile
from app.schemas.rocket import EllipticalFinsConfig
from app.simulation.engine import build_simulation, run_simulation, summarize_flight
from app.su2 import (
    Su2Job,
    case_config,
    executable,
    exterior,
    read_breakdown,
    read_history,
)
from app.su2_drag import Su2Function, friction_drag, geometry_hash, su2_report

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _has_su2() -> bool:
    try:
        return executable() is not None
    except ValueError:
        return False


def _write_history(
    path: Path,
    *,
    rows: int = 360,
    cd: float = 0.38,
    rho0: float = -3.2,
    rho1: float = -7.0,
) -> None:
    lines = [
        '  "Inner_Iter"  , "rms[Rho]" , "rms[RhoU]" , "rms[RhoV]" , '
        '"rms[RhoW]" , "rms[RhoE]" , "rms[nu]" , "CD" , "CL"  '
    ]
    for i in range(rows):
        frac = min(1.0, i / max(1, rows - 80))
        rho = rho0 + (rho1 - rho0) * frac
        drag = cd + (0.04 * (1.0 - frac)) + (1e-5 if i % 2 else -1e-5)
        lines.append(f"{i}, {rho:.8f}, -6.5, -6.5, -6.5, -6.5, -7.2, {drag:.8f}, 0.0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _boattail_design(design: RocketDesign) -> RocketDesign:
    """A 25 mm forebody, 20 mm finned body and 15 mm base joined by two cones."""
    payload = design.model_dump(mode="json")
    parts = payload["components"]
    body = next(c for c in parts if c["id"] == "body-1")
    fins = next(c for c in parts if c["id"] == "fins-1")
    body.update(position=0.5, length=0.1)
    aft = {**body, "id": "body-2", "position": 0.05, "length": 0.4}
    aft["outer_radius"] = 0.02
    fins["surface"].update(rocket_radius=0.02, position=0.2)
    parts.append(aft)
    for name, position, top, bottom in (
        ("transition", 0.5, 0.025, 0.02),
        ("boattail", 0.05, 0.02, 0.015),
    ):
        surface = {
            "surface_type": "tail",
            "position": position,
            "rocket_radius": 0.025,
            "top_radius": top,
            "bottom_radius": bottom,
            "length": 0.05,
        }
        parts.append(
            {
                "id": name,
                "name": name,
                "material": body["material"],
                "component_type": "surface",
                "surface": surface,
                "thickness": 0.001,
            }
        )
    return RocketDesign.model_validate_json(json.dumps(payload))


def _sample_su2_drag(design: RocketDesign, scale: float = 1.0) -> Su2Drag:
    radius = next(
        c.outer_radius for c in design.components if c.component_type == "body_tube"
    )
    points = [
        (0.05, 58243.0, 0.714 * scale),
        (0.1, 116486.0, 0.520 * scale),
        (0.3, 349458.0, 0.363 * scale),
        (0.5, 582430.0, 0.339 * scale),
    ]
    return Su2Drag(
        step_sha256=design.step_airframe.sha256,
        geometry_sha256=geometry_hash(design),
        mesh_sha256="a" * 64,
        solver_version="8.6.0",
        gmsh_version="4.15.2",
        min_sicn=0.12,
        level="standard",
        reference_area_m2=math.pi * radius**2,
        sectors=8,
        nodes=4583,
        cells=17331,
        samples=[
            Su2Sample(
                mach=mach,
                reynolds_diameter=reynolds,
                cd=cd,
                iterations=700,
                cd_range=1e-4,
                log_rms_density=-7.1,
                residual_drop=2.9,
            )
            for mach, reynolds, cd in points
        ],
    )


class Su2SchemaAndDragTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())

    def test_schema_round_trip_and_convergence_contracts(self):
        options = Su2Options()
        self.assertEqual(options.mach, [0.05, 0.1, 0.3, 0.5])
        table = _sample_su2_drag(self.design)
        with_su2 = self.design.model_copy(
            update={"su2_drag": table, "automatic_drag": None, "component_drag": []}
        )
        cfg, _ = compile_design(with_su2)
        for model in (options, table.samples[0], table, cfg.rocket, with_su2):
            with self.subTest(model=type(model).__name__):
                encoded = model.model_dump_json()
                restored = type(model).model_validate_json(encoded)
                self.assertEqual(encoded, restored.model_dump_json())

        for bad_mach in (
            [0.3],
            [0.04, 0.2],
            [0.1, 3.01],
            [0.2, 0.2],
            [0.4, 0.2],
            [0.05 + 0.05 * i for i in range(17)],
        ):
            with self.subTest(mach=bad_mach), self.assertRaises(ValidationError):
                Su2Options(mach=bad_mach)
        for bad_iter in (399, 10001):
            with self.subTest(iterations=bad_iter), self.assertRaises(ValidationError):
                Su2Options(iterations=bad_iter)

        base_sample = table.samples[0].model_dump()
        for override in (
            {"log_rms_density": -4.49},
            {"residual_drop": 1.49},
            {"cd_range": base_sample["cd"] * 0.0051},
            {"iterations": 299},
        ):
            with self.subTest(override=override), self.assertRaises(ValidationError):
                Su2Sample(**{**base_sample, **override})

        with self.assertRaisesRegex(ValidationError, "SU2 전체 항력"):
            self.design.model_copy(update={"su2_drag": table}).model_validate_json(
                self.design.model_copy(update={"su2_drag": table}).model_dump_json()
            )
        no_step = with_su2.model_copy(update={"step_airframe": None})
        with self.assertRaisesRegex(ValidationError, "SU2 전체 항력"):
            RocketDesign.model_validate_json(no_step.model_dump_json())
        bad_area = cfg.rocket.model_copy(
            update={"su2_drag": table.model_copy(update={"reference_area_m2": 0.01})}
        )
        with self.assertRaisesRegex(ValidationError, "frontal area"):
            RocketConfig.model_validate_json(bad_area.model_dump_json())

    def test_exterior_moldline_profiles_and_guards(self):
        # Non-flush motor positions and Ra finishes do not affect smooth closed-base CFD.
        adjusted = self.design.model_copy(deep=True)
        adjusted.motor_position = -0.015
        adjusted.components[2].surface_finish = SurfaceFinishConfig(
            name="Machined", roughness_m=1.6e-6, roughness_type="ra"
        )
        shape = exterior(adjusted)
        self.assertAlmostEqual(shape["length"], 0.8)
        self.assertAlmostEqual(shape["radius"], 0.025)
        self.assertEqual(shape["count"], 4)
        self.assertEqual(shape["nose"], [[0.0, 0.0], [0.2, 0.025]])
        self.assertEqual(len(shape["fin"]), 4)
        self.assertEqual(shape["fin"][0], [0.66, 0.025])
        self.assertEqual(shape["fin"][-1], [0.78, 0.025])

        # Triangular fins (tip_chord == 0) deduplicate the apex to 3 outer points.
        delta_fin = self.design.model_copy(deep=True)
        fins = next(c for c in delta_fin.components if c.id == "fins-1")
        fins.surface.tip_chord = 0.0
        fins.surface.sweep_length = 0.06
        nose = next(c for c in delta_fin.components if c.id == "nose")
        nose.surface.kind = "ogive"
        delta_shape = exterior(delta_fin)
        self.assertEqual(len(delta_shape["nose"]), 33)
        self.assertEqual(len(delta_shape["fin"]), 3)

        # Elliptical fins retain root leading and trailing endpoints around 33 points.
        elliptical = self.design.model_copy(deep=True)
        efins = next(c for c in elliptical.components if c.id == "fins-1")
        efins.surface = EllipticalFinsConfig(
            position=0.14, root_chord=0.12, span=0.065, n=3, rocket_radius=0.025
        )
        eshape = exterior(elliptical)
        self.assertEqual(eshape["count"], 3)
        self.assertEqual(len(eshape["fin"]), 33)
        self.assertEqual(eshape["fin"][0], [0.66, 0.025])
        self.assertEqual(eshape["fin"][-1], [0.78, 0.025])

        # Reject invalid airframe envelopes.
        with self.assertRaisesRegex(ValueError, "STEP"):
            exterior(self.design.model_copy(update={"step_airframe": None}))
        many_thick = self.design.model_copy(deep=True)
        mfins = next(c for c in many_thick.components if c.id == "fins-1")
        mfins.surface.n = 16
        mfins.thickness = 0.009
        with self.assertRaisesRegex(ValueError, "격자 생성 범위"):
            exterior(many_thick)
        too_many = self.design.model_copy(deep=True)
        next(c for c in too_many.components if c.id == "fins-1").surface.n = 17
        with self.assertRaisesRegex(ValueError, "3~16개"):
            exterior(too_many)
        canted = self.design.model_copy(deep=True)
        next(c for c in canted.components if c.id == "fins-1").surface.cant_angle = 2.0
        with self.assertRaisesRegex(ValueError, "uncanted"):
            exterior(canted)

    def test_exterior_follows_diameter_changes(self):
        design = _boattail_design(self.design)
        shape = exterior(design)
        np.testing.assert_allclose(shape["nose"][-1], [0.2, 0.025])
        np.testing.assert_allclose(
            shape["body"],
            [[0.2, 0.025], [0.3, 0.025], [0.35, 0.02], [0.75, 0.02], [0.8, 0.015]],
        )
        # The largest body sets the reference; fins start on their own tube.
        self.assertAlmostEqual(shape["radius"], 0.025)
        self.assertAlmostEqual(shape["fin_radius"], 0.02)
        self.assertAlmostEqual(shape["span_radius"], 0.02 + 0.065)
        self.assertAlmostEqual(shape["fin"][0][1], 0.02)
        self.assertNotEqual(geometry_hash(design), geometry_hash(self.design))

        # CAD rounding between two tubes of one diameter does not create a cone.
        split = json.loads(self.design.model_dump_json())
        tube = next(c for c in split["components"] if c["id"] == "body-1")
        aft = {**tube, "id": "body-2", "length": 0.3}
        aft["outer_radius"] = 0.025 * (1 + 1e-9)
        tube.update(position=0.3, length=0.3)
        split["components"].append(aft)
        split = RocketDesign.model_validate_json(json.dumps(split))
        np.testing.assert_allclose(
            exterior(split)["body"], [[0.2, 0.025], [0.8, 0.025]], rtol=1e-12
        )

        self.assertEqual(len(exterior(self.design)["body"]), 2)

    def test_surface_finish_and_measured_bevels_reach_the_result(self):
        design = self.design.model_copy(deep=True)
        shape = exterior(design)
        table = _sample_su2_drag(design)
        table.surfaces = [DragSurface.model_validate(s) for s in shape["surfaces"]]
        for sample in table.samples:
            sample.cd_pressure = 0.1
            sample.skin_friction = sample.cd - 0.1
        design = design.model_copy(update={"su2_drag": table, "automatic_drag": None})
        smooth, _ = compile_design(design)
        rough = design.model_copy(deep=True)
        for part in rough.components:
            if part.component_type == "body_tube":
                part.surface_finish = SurfaceFinishConfig(
                    name="sanded",
                    roughness_m=1e-4,
                    roughness_type="equivalent_sand_grain",
                )
        coarse, report = compile_design(rough)
        at = (0, 0, 0.3, 349458.0, 0, 0, 0)
        cds = [Su2Function(c.rocket.su2_drag)(*at) for c in (smooth, coarse)]
        self.assertGreater(cds[1], 1.1 * cds[0])
        self.assertAlmostEqual(
            report["aerodynamics"]["samples"][2]["total_off"], cds[1], places=6
        )

        self.assertEqual(shape["bevel"], 0.25)
        for part in design.components:
            if part.component_type == "surface" and part.surface.surface_type.endswith(
                "_fins"
            ):
                part.fin_section = "hexagonal"
                part.fin_profile = FinProfile(
                    stations=[(0, 0), (0.1, 1), (0.9, 1), (1, 0)]
                )
        self.assertAlmostEqual(exterior(design)["bevel"], 0.1)

    def test_subsonic_warning_is_independent_of_diameter_changes(self):
        for design, has_tail in (
            (self.design, False),
            (_boattail_design(self.design), True),
        ):
            for machs, subsonic in (
                ((0.05, 0.5), True),
                ((0.9, 1.2), True),
                ((1.0, 1.2), False),
                ((1.05, 2.0), False),
            ):
                with self.subTest(has_tail=has_tail, machs=machs):
                    table = _sample_su2_drag(design)
                    table.samples = table.samples[:2]
                    for sample, mach in zip(table.samples, machs, strict=True):
                        sample.mach = mach
                    solved = design.model_copy(
                        update={"su2_drag": table, "automatic_drag": None}
                    )
                    notes = su2_report(solved).notes
                    warnings = [n for n in notes if "NACA RM L53I01" in n]
                    self.assertEqual(len(warnings), int(subsonic))
                    if subsonic:
                        for text in ("Mach 0.9", "32–59%", "transonic_v1", "Mach 1.2"):
                            self.assertIn(text, warnings[0])
                    self.assertEqual(
                        any("boattail is overestimated" in n for n in notes), has_tail
                    )

    def test_hidden_fin_root_may_not_emerge_through_a_steep_cone(self):
        from app.su2_mesh import _fin_tool

        shape = {
            "body": [[0.2, 0.01], [0.3, 0.01], [0.301, 0.02], [0.8, 0.02]],
            "fin": [[0.302, 0.02], [0.402, 0.06], [0.45, 0.06], [0.45, 0.02]],
            "fin_radius": 0.02,
            "span_radius": 0.06,
            "thickness": 0.002,
            "fin_section": "double_wedge",
        }
        with self.assertRaisesRegex(ValueError, "급한 직경 변화"):
            _fin_tool(None, shape, None, None)

    def test_failed_mach_is_retried_once_with_fixed_time_steps(self):
        configs = []

        def run(job, command, log, seconds):
            configs.append((log.parent / "run.cfg").read_text(encoding="ascii"))
            text = "Release 8.6.0\nExit Success (SU2_CFD)\n"
            if passing and len(configs) > 1:
                text += "All convergence criteria satisfied.\n"
            log.write_text(text, encoding="utf-8")
            _write_history(log.parent / "history.csv", rows=360, cd=0.37)

        shape = exterior(self.design)
        options = Su2Options(mach=[0.8, 1.05], level="preview", iterations=600)
        for passing in (True, False):
            configs.clear()
            job = Su2Job(self.root / f"retry-{passing}")
            job.folder.mkdir()
            with patch.object(Su2Job, "_run", autospec=True, side_effect=run):
                if passing:
                    samples, version = job.sweep("SU2_CFD", shape, [], options)
                    self.assertEqual([s.mach for s in samples], [0.8, 1.05])
                    self.assertEqual(version, "8.6.0")
                    self.assertEqual(len(configs), 3)
                    self.assertTrue((job.folder / "case-01-first").is_dir())
                else:
                    with self.assertRaisesRegex(ValueError, "수렴하지 않았습니다"):
                        job.sweep("SU2_CFD", shape, [], options)
                    self.assertEqual(len(configs), 2)
            self.assertIn("CFL_ADAPT= YES", configs[0])
            self.assertIn("CFL_ADAPT= NO", configs[1])
            # Only the time step changes between attempts.
            first, second = (
                [x for x in text.splitlines() if not x.startswith("CFL_")]
                for text in configs[:2]
            )
            self.assertEqual(first, second)

    def test_case_config_and_history_reader(self):
        shape = exterior(self.design)
        re_low, cfg_low = case_config(shape, 0.05, 1500)
        re_mid, cfg_mid = case_config(shape, 0.3, 1500)
        _, cfg_short = case_config(shape, 0.05, 400)
        self.assertAlmostEqual(re_mid / re_low, 6.0)
        self.assertIn("CONV_STARTITER= 700", cfg_low)
        self.assertIn("CONV_STARTITER= 450", cfg_mid)
        self.assertIn("CONV_STARTITER= 398", cfg_short)
        expected_sector = math.pi * 0.025**2 / 8
        self.assertIn(f"REF_AREA= {expected_sector:.15g}", cfg_mid)

        history = self.root / "history.csv"
        _write_history(history, rows=360, cd=0.3625)
        sample = read_history(history, 0.3, re_mid)
        self.assertAlmostEqual(sample.cd, 0.3625, places=4)
        self.assertEqual(sample.iterations, 360)
        self.assertLess(sample.log_rms_density, -6.9)
        self.assertGreater(sample.residual_drop, 3.0)

        short = self.root / "short.csv"
        _write_history(short, rows=250)
        with self.assertRaisesRegex(ValueError, "너무 짧습니다"):
            read_history(short, 0.3, re_mid)

        missing_col = self.root / "missing.csv"
        missing_col.write_text("Inner_Iter,CD\n0,0.4\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "잔차 열"):
            read_history(missing_col, 0.3, re_mid)

        gap = self.root / "gap.csv"
        _write_history(gap, rows=310)
        lines = gap.read_text(encoding="utf-8").splitlines()
        lines[10] = "999" + lines[10][lines[10].index(",") :]
        gap.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "누락된 반복"):
            read_history(gap, 0.3, re_mid)

    def test_fin_section_schema_breakdown_and_reynolds_altitude_scaling(self):
        # Validate FinSection constraints on SurfaceDesign and Su2Sample decomposition.
        bad_nose = self.design.model_copy(deep=True)
        nose = next(c for c in bad_nose.components if c.id == "nose")
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate(
                {
                    **bad_nose.model_dump(mode="json"),
                    "components": [
                        {**c.model_dump(mode="json"), "fin_section": "double_wedge"}
                        if c.id == nose.id
                        else c.model_dump(mode="json")
                        for c in bad_nose.components
                    ],
                }
            )
        elliptical = self.design.model_copy(deep=True)
        efin = next(c for c in elliptical.components if c.id == "fins-1")
        efin.surface = EllipticalFinsConfig(
            position=0.14, root_chord=0.12, span=0.065, n=3, rocket_radius=0.025
        )
        with self.assertRaises(ValidationError):
            RocketDesign.model_validate(
                {
                    **elliptical.model_dump(mode="json"),
                    "components": [
                        {**c.model_dump(mode="json"), "fin_section": "hexagonal"}
                        if c.id == "fins-1"
                        else c.model_dump(mode="json")
                        for c in elliptical.components
                    ],
                }
            )

        with self.assertRaises(ValidationError):
            Su2Sample(
                mach=1.2,
                reynolds_diameter=1.4e6,
                cd=0.45,
                cd_pressure=0.22,
                iterations=500,
                cd_range=1e-4,
                log_rms_density=-6.0,
                residual_drop=2.5,
            )
        with self.assertRaises(ValidationError):
            Su2Sample(
                mach=1.2,
                reynolds_diameter=1.4e6,
                cd=0.45,
                cd_pressure=0.20,
                skin_friction=0.20,
                iterations=500,
                cd_range=1e-4,
                log_rms_density=-6.0,
                residual_drop=2.5,
            )

        # Verify forces_breakdown.dat parsing and pressure+turbulent friction assembly.
        breakdown = self.root / "forces_breakdown.dat"
        breakdown.write_text(
            "Surface breakdown\n"
            "Total CD:       0.210250 | Pressure CD: 0.210000 | Friction CD: 0.000250\n",
            encoding="utf-8",
        )
        cd_p, cd_v = read_breakdown(breakdown)
        self.assertAlmostEqual(cd_p, 0.21)
        self.assertAlmostEqual(cd_v, 0.00025)
        history = self.root / "supersonic_history.csv"
        _write_history(history, rows=480, cd=0.21025)
        decomposed = read_history(
            history,
            1.5,
            1.75e6,
            breakdown_path=breakdown,
            skin_friction=0.245,
        )
        self.assertAlmostEqual(decomposed.cd_pressure, 0.21, places=5)
        self.assertAlmostEqual(decomposed.skin_friction, 0.245, places=5)
        self.assertAlmostEqual(decomposed.cd, 0.455, places=5)
        with self.assertRaisesRegex(ValueError, "모두 필요"):
            read_history(history, 1.5, 1.75e6, breakdown_path=breakdown)
        bad_bd = self.root / "bad_breakdown.dat"
        bad_bd.write_text("No total drag line here\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Total CD"):
            read_breakdown(bad_bd)

        # geometry_hash treats None and "square" identically, and invalidates on wedge/hexagonal.
        explicit_square = self.design.model_copy(deep=True)
        next(
            c for c in explicit_square.components if c.id == "fins-1"
        ).fin_section = "square"
        wedge_design = self.design.model_copy(deep=True)
        next(
            c for c in wedge_design.components if c.id == "fins-1"
        ).fin_section = "double_wedge"
        hex_design = self.design.model_copy(deep=True)
        next(
            c for c in hex_design.components if c.id == "fins-1"
        ).fin_section = "hexagonal"
        self.assertEqual(geometry_hash(self.design), geometry_hash(explicit_square))
        self.assertNotEqual(geometry_hash(self.design), geometry_hash(wedge_design))
        self.assertNotEqual(geometry_hash(wedge_design), geometry_hash(hex_design))

        # Modern Su2Function interpolates pressure Cd and evaluates local-Re turbulent friction.
        shape = exterior(wedge_design, fin_section="double_wedge")
        surfaces = [DragSurface.model_validate(s) for s in shape["surfaces"]]
        area = math.pi * shape["radius"] ** 2
        samples = []
        for mach, re_d, cdp in (
            (0.5, 5.8e5, 0.14),
            (1.5, 1.74e6, 0.25),
            (2.5, 2.9e6, 0.18),
        ):
            sf = friction_drag(surfaces, area, mach, re_d)
            samples.append(
                Su2Sample(
                    mach=mach,
                    reynolds_diameter=re_d,
                    cd=cdp + sf,
                    cd_pressure=cdp,
                    skin_friction=sf,
                    iterations=520,
                    cd_range=8e-5,
                    log_rms_density=-6.4,
                    residual_drop=3.1,
                )
            )
        modern_table = Su2Drag(
            step_sha256=wedge_design.step_airframe.sha256,
            geometry_sha256=geometry_hash(wedge_design),
            mesh_sha256="b" * 64,
            solver_version="8.6.0",
            gmsh_version="4.15.2",
            level="standard",
            fin_section="double_wedge",
            reference_area_m2=area,
            sectors=8,
            nodes=6456,
            cells=25521,
            min_sicn=0.005,
            surfaces=surfaces,
            samples=samples,
        )
        encoded = modern_table.model_dump_json()
        self.assertEqual(
            encoded, Su2Drag.model_validate_json(encoded).model_dump_json()
        )
        fn = Su2Function(modern_table)
        self.assertAlmostEqual(fn(0, 0, 1.5, 1.74e6, 0, 0, 0), samples[1].cd, places=9)
        # Higher altitude (lower Re_D at same Mach) increases turbulent Cf physically.
        high_alt_cd = fn(0, 0, 1.5, 1.74e5, 0, 0, 0)
        self.assertGreater(high_alt_cd, samples[1].cd)
        mid_cd = fn(0, 0, 1.0, 1.16e6, 0, 0, 0)
        expected_mid = 0.5 * (0.14 + 0.25) + friction_drag(surfaces, area, 1.0, 1.16e6)
        self.assertAlmostEqual(mid_cd, expected_mid, places=9)
        self.assertAlmostEqual(
            fn(math.radians(17), 0, 1.0, 1.16e6, 0, 0, 0), 1.3 * expected_mid
        )

        # Changing fin_section after solving invalidates cached SU2 table.
        compiled_design = wedge_design.model_copy(
            update={
                "su2_drag": modern_table,
                "automatic_drag": None,
                "component_drag": [],
            }
        )
        _, rep = compile_design(compiled_design)
        self.assertIn("double-wedge", rep["aerodynamics"]["notes"][0])
        self.assertIn("NACA RM L53I01", " ".join(rep["aerodynamics"]["notes"]))
        mutated_sec = compiled_design.model_copy(deep=True)
        next(
            c for c in mutated_sec.components if c.id == "fins-1"
        ).fin_section = "hexagonal"
        with self.assertRaisesRegex(ValueError, "STEP 형상이 변경되었습니다"):
            compile_design(mutated_sec)

    def test_geometry_hash_flight_simulation_and_monte_carlo_scaling(self):
        low_table = _sample_su2_drag(self.design, scale=0.8)
        high_table = _sample_su2_drag(self.design, scale=2.2)
        fn = Su2Function(low_table)
        self.assertAlmostEqual(fn(0, 0, 0.0, 1e4, 0, 0, 0), low_table.samples[0].cd)
        self.assertAlmostEqual(fn(0, 0, 0.05, 1e4, 0, 0, 0), low_table.samples[0].cd)
        self.assertAlmostEqual(
            fn(0, 0, 0.2, 2e5, 0, 0, 0),
            0.5 * (low_table.samples[1].cd + low_table.samples[2].cd),
        )
        with self.assertRaisesRegex(ValueError, "exceeds the SU2 drag table limit"):
            fn(0, 0, 0.51, 5e5, 0, 0, 0)
        with self.assertRaisesRegex(ValueError, "Invalid Mach"):
            fn(0, 0, -0.01, 0, 0, 0, 0)

        # Internal mass, wall thickness and material changes keep SU2 drag valid.
        edited = self.design.model_copy(
            deep=True,
            update={
                "su2_drag": low_table,
                "automatic_drag": None,
                "component_drag": [],
            },
        )
        edited.components[0].mass = 0.95
        edited.components[2].thickness = 0.0015
        edited.materials["body_stock"].density = 1350.0
        cfg_low, report = compile_design(edited)
        self.assertEqual(report["aerodynamics"]["model"], "su2_rans_sa_v1")

        # Changing any external moldline dimension invalidates the cached SU2 table.
        for mutate in (
            lambda d: setattr(d.components[2], "length", 0.61),
            lambda d: setattr(d.components[2], "outer_radius", 0.026),
            lambda d: setattr(d.components[3].surface, "kind", "ogive"),
            lambda d: setattr(d.components[4].surface, "span", 0.07),
            lambda d: setattr(d.components[4], "thickness", 0.0025),
        ):
            changed = edited.model_copy(deep=True)
            mutate(changed)
            with self.assertRaisesRegex(ValueError, "STEP 형상이 변경되었습니다"):
                compile_design(changed)

        # Compare trajectories across serialized worker SimulationConfig boundaries.
        apogees = []
        speeds = []
        for table in (low_table, high_table):
            candidate = self.design.model_copy(
                update={
                    "su2_drag": table,
                    "automatic_drag": None,
                    "component_drag": [],
                }
            )
            cfg, rep = compile_design(candidate)
            restored = SimulationConfig.model_validate_json(cfg.model_dump_json())
            rocket, env = build_simulation(restored)
            for row in rep["aerodynamics"]["samples"]:
                self.assertAlmostEqual(row["cp_m"], rocket.cp_position(row["mach"]))
                self.assertAlmostEqual(
                    row["lift_slope_per_rad"],
                    rocket.total_lift_coeff_der(row["mach"]),
                )
            summary = summarize_flight(run_simulation(rocket, env, restored.flight))
            self.assertTrue(summary["landed"])
            apogees.append(summary["apogee_agl_m"])
            speeds.append(summary["max_speed_m_s"])
        self.assertGreater(apogees[0], apogees[1])
        self.assertGreater(speeds[0], speeds[1])

        # Monte Carlo drag_factor scales the resolved SU2 7D drag functions.
        scaled_rocket, _ = build_simulation(
            cfg_low,
            draw=MonteCarloDraw(
                trial=1,
                recovery_seed=1,
                wind_east_offset_m_s=0.0,
                wind_north_offset_m_s=0.0,
                mass_factor=1.0,
                drag_factor=1.25,
            ),
        )
        nominal_rocket, _ = build_simulation(cfg_low)
        disabled, _ = compile_design(
            edited.model_copy(update={"angle_of_attack_drag": "off"})
        )
        original_rocket, _ = build_simulation(disabled)
        baseline = fn(0, 0, 0.25, 2.5e5, 0, 0, 0)
        args = (0, math.radians(17), 0.25, 2.5e5, 0, 0, 0)
        self.assertEqual(original_rocket.power_on_drag_7d(*args), baseline)
        self.assertAlmostEqual(nominal_rocket.power_on_drag_7d(*args), 1.3 * baseline)
        self.assertAlmostEqual(nominal_rocket.power_off_drag_7d(*args), 1.3 * baseline)
        self.assertAlmostEqual(
            scaled_rocket.power_off_drag_7d(*args),
            1.25 * nominal_rocket.power_off_drag_7d(*args),
        )
        self.assertAlmostEqual(
            scaled_rocket.power_on_drag_7d(*args),
            1.25 * nominal_rocket.power_on_drag_7d(*args),
        )

        # Exceeding the SU2 table's maximum Mach halts flight integration.
        supersonic_attempt = self.design.model_copy(
            deep=True,
            update={
                "su2_drag": low_table,
                "automatic_drag": None,
                "component_drag": [],
            },
        )
        supersonic_attempt.motor.thrust_source = [
            (0.0, 0.0),
            (0.05, 900.0),
            (0.95, 900.0),
            (1.0, 0.0),
        ]
        fast_cfg, _ = compile_design(supersonic_attempt)
        fast_rocket, fast_env = build_simulation(fast_cfg)
        with self.assertRaisesRegex(ValueError, "exceeds the SU2 drag table limit"):
            run_simulation(fast_rocket, fast_env, fast_cfg.flight)

    def test_bridge_lifecycle_cancellation_and_cli(self):
        # Local curve file reference in a desktop session survives SU2 solve.
        desktop_design = self.design.model_copy(deep=True)
        desktop_design.motor.thrust_source = "authorized-thrust.csv"

        def fake_run(job_self, command, log, seconds):
            log.parent.mkdir(parents=True, exist_ok=True)
            if log.name == "mesh.log":
                log.write_text("Gmsh ok\n", encoding="utf-8")
                (job_self.folder / "flow.su2").write_text(
                    "NDIME= 3\n", encoding="ascii"
                )
                (job_self.folder / "mesh.json").write_text(
                    json.dumps(
                        {
                            "nodes": 1200,
                            "cells": 4500,
                            "gmsh": "4.15.2",
                            "min_sicn": 0.09,
                        }
                    ),
                    encoding="utf-8",
                )
            else:
                log.write_text(
                    "Release 8.6.0\nAll convergence criteria satisfied.\n"
                    "Exit Success (SU2_CFD)\n",
                    encoding="utf-8",
                )
                _write_history(log.parent / "history.csv", rows=360, cd=0.37)

        bridge = DesktopBridge(library_dir=self.root / "lib")
        opts = Su2Options(mach=[0.1, 0.3], level="preview", iterations=600)
        with (
            patch("app.su2.executable", return_value="/mock/SU2_CFD"),
            patch.object(Su2Job, "_run", autospec=True, side_effect=fake_run),
            patch.object(Su2Job, "mesher", return_value=["mesher"]),
        ):
            solved = StepRocketImport.model_validate_json(
                json.dumps(
                    bridge.solve_su2(
                        desktop_design.model_dump_json(), opts.model_dump_json()
                    )
                )
            )
        self.assertEqual(solved.design.motor.thrust_source, "authorized-thrust.csv")
        self.assertEqual(solved.design.su2_drag.solver_version, "8.6.0")
        self.assertIsNone(solved.design.automatic_drag)
        self.assertEqual(bridge.su2_status(), "")

        # Concurrent guard, status polling and cancellation.
        entered = threading.Event()

        def blocking_run(job_self, command, log, seconds):
            entered.set()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                job_self._check()
                time.sleep(0.02)

        errors = []
        with (
            patch("app.su2.executable", return_value="/mock/SU2_CFD"),
            patch.object(Su2Job, "_run", autospec=True, side_effect=blocking_run),
            patch.object(Su2Job, "mesher", return_value=["mesher"]),
        ):
            worker = threading.Thread(
                target=lambda: self._capture_error(
                    lambda: bridge.solve_su2(
                        self.design.model_dump_json(), opts.model_dump_json()
                    ),
                    errors,
                )
            )
            worker.start()
            self.assertTrue(entered.wait(2))
            self.assertIn("Gmsh", bridge.su2_status())
            with self.assertRaisesRegex(ValueError, "다른 SU2 해석이 진행 중"):
                bridge.solve_su2(self.design.model_dump_json(), opts.model_dump_json())
            bridge.cancel_su2()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIn("취소", str(errors[0]))
        self.assertEqual(bridge.su2_status(), "")

        # Missing executable.
        with (
            patch.dict("os.environ", {"SU2_RUN": str(self.root / "missing")}),
            self.assertRaisesRegex(ValueError, "SU2_CFD를 찾지 못했습니다"),
        ):
            executable()
        # CLI su2-rocket writes portable .uarc and refuses overwriting existing output.
        out = self.root / "solved.uarc"
        stdout = io.StringIO()
        with (
            patch("app.su2.executable", return_value="/mock/SU2_CFD"),
            patch.object(Su2Job, "_run", autospec=True, side_effect=fake_run),
            patch.object(Su2Job, "mesher", return_value=["mesher"]),
            patch(
                "sys.argv",
                [
                    "uarc-data",
                    "su2-rocket",
                    str(EXAMPLES / "rocket.uarc"),
                    "--output",
                    str(out),
                    "--mach",
                    "0.1",
                    "0.3",
                    "--level",
                    "preview",
                    "--iterations",
                    "600",
                ],
            ),
            redirect_stdout(stdout),
        ):
            cli.main()
        cli_report = json.loads(stdout.getvalue())
        self.assertEqual(
            cli_report["mass_properties"]["aerodynamics"]["model"], "su2_rans_sa_v1"
        )
        notes = cli_report["mass_properties"]["aerodynamics"]["notes"]
        self.assertIn("NACA RM L53I01", " ".join(notes))
        self.assertEqual(solved.mass_properties.aerodynamics.notes, notes)
        reloaded = validate_design_file(out.read_bytes())
        self.assertEqual(len(reloaded.su2_drag.samples), 2)
        self.assertEqual(su2_report(reloaded).notes, notes)

        stderr = io.StringIO()
        with (
            patch(
                "sys.argv",
                [
                    "uarc-data",
                    "su2-rocket",
                    str(EXAMPLES / "rocket.uarc"),
                    "--output",
                    str(out.with_suffix("")),
                ],
            ),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as exit_ctx,
        ):
            cli.main()
        self.assertEqual(exit_ctx.exception.code, 1)
        self.assertIn("Choose a new .uarc output file", stderr.getvalue())

    def test_cli_json_survives_a_legacy_console_encoding(self):
        for encoding in ("cp949", "utf-8"):
            raw = io.BytesIO()
            with redirect_stdout(io.TextIOWrapper(raw, encoding=encoding)) as stream:
                cli.print_json({"note": "Mach 0\u20130.7 · 항력"})
                stream.flush()
            self.assertEqual(
                json.loads(raw.getvalue().decode(encoding))["note"],
                "Mach 0\u20130.7 · 항력",
            )

    @staticmethod
    def _capture_error(fn, sink):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            sink.append(exc)


@unittest.skipUnless(importlib.util.find_spec("gmsh"), "optional Gmsh mesher")
class LiveGmshMeshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())

    def test_gmsh_builds_sector_meshes_for_supported_geometries(self):
        import gmsh

        from app.su2_mesh import build_mesh

        ogive_delta = self.design.model_copy(deep=True)
        next(c for c in ogive_delta.components if c.id == "nose").surface.kind = "ogive"
        dfins = next(c for c in ogive_delta.components if c.id == "fins-1")
        dfins.surface.tip_chord = 0.0
        dfins.surface.sweep_length = 0.06

        elliptical = self.design.model_copy(deep=True)
        efins = next(c for c in elliptical.components if c.id == "fins-1")
        efins.surface = EllipticalFinsConfig(
            position=0.14, root_chord=0.12, span=0.065, n=3, rocket_radius=0.025
        )

        for label, candidate, section in (
            ("conical_trapezoidal_square", self.design, "square"),
            ("conical_trapezoidal_wedge", self.design, "double_wedge"),
            ("conical_trapezoidal_hexagonal", self.design, "hexagonal"),
            ("ogive_triangular_square", ogive_delta, "square"),
            ("ogive_triangular_wedge", ogive_delta, "double_wedge"),
            ("conical_elliptical", elliptical, "square"),
            (
                "transition_boattail_wedge",
                _boattail_design(self.design),
                "double_wedge",
            ),
        ):
            with self.subTest(case=label):
                folder = self.root / label
                folder.mkdir()
                gmsh.initialize([], readConfigFiles=False)
                try:
                    gmsh.option.setNumber("General.NumThreads", 1)
                    gmsh.model.add(label)
                    shape = exterior(candidate, fin_section=section)
                    previous = Path.cwd()
                    try:
                        import os

                        os.chdir(folder)
                        info = build_mesh(gmsh, shape, "preview")
                    finally:
                        os.chdir(previous)
                finally:
                    gmsh.finalize()
                self.assertGreater(info["min_sicn"], 0)
                self.assertGreaterEqual(info["nodes"], 50)
                mesh_text = (folder / "flow.su2").read_text(encoding="ascii")
                for marker in ("rocket", "farfield", "sym0", "sym1"):
                    self.assertIn(f"MARKER_TAG= {marker}", mesh_text)

    def test_hexagonal_mesh_has_the_ridge_at_the_measured_bevel(self):
        import gmsh

        from app.su2_mesh import _fin_tool

        design = self.design.model_copy(deep=True)
        fins = next(c for c in design.components if c.id == "fins-1")
        fins.fin_section = "hexagonal"
        fins.surface.tip_chord = fins.surface.root_chord
        fins.surface.sweep_length = 0.0
        occ = gmsh.model.occ

        def points(coords, z=0.0):
            return [occ.addPoint(x, y, z) for x, y in coords]

        def lines(tags):
            return [occ.addLine(a, b) for a, b in zip(tags, tags[1:], strict=False)]

        for bevel in (None, 0.1):
            if bevel is not None:
                fins.fin_profile = FinProfile(
                    stations=[(0, 0), (bevel, 1), (1 - bevel, 1), (1, 0)]
                )
            shape = exterior(design)
            gmsh.initialize([], readConfigFiles=False)
            try:
                gmsh.option.setNumber("General.Terminal", 0)
                volume = _fin_tool(occ, shape, points, lines)
                occ.synchronize()
                corners = gmsh.model.getBoundary(volume, recursive=True)
                xyz = np.array([gmsh.model.getValue(0, p, []) for _, p in corners])
            finally:
                gmsh.finalize()
            x = np.unique(xyz[:, 0].round(9))
            stations = (x - x[0]) / (x[-1] - x[0])
            edge = bevel or 0.25
            np.testing.assert_allclose(stations, [0, edge, 1 - edge, 1], atol=1e-6)


@unittest.skipUnless(
    importlib.util.find_spec("gmsh") and _has_su2(), "optional Gmsh + SU2 solver"
)
class LiveSu2IntegrationTests(unittest.TestCase):
    def test_live_sst_layers_saved_and_replayed(self):
        with tempfile.TemporaryDirectory() as tmp:
            design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
            options = Su2Options(
                mach=[0.05, 0.3], level="preview", iterations=4500, body_layers="SST"
            )
            folder = Path(tmp) / "layered"
            solved = Su2Job(folder).solve(design, options)
            payload = solved.design.model_dump_json()
            table = solved.design.su2_drag
            self.assertEqual(
                table.body_mesh_sha256,
                hashlib.sha256((folder / "body" / "flow.su2").read_bytes()).hexdigest(),
            )
            for sample in table.samples:
                body = sample.body_solution
                self.assertLess(body.max_y_plus, 5)
                self.assertAlmostEqual(
                    sample.cd,
                    body.pressure_cd + body.fin_pressure_cd + sample.skin_friction,
                )
        with patch("app.su2.executable", side_effect=AssertionError):
            cfg, report = compile_design(validate_design_file(payload))
            self.assertEqual(report["aerodynamics"]["model"], "su2_rans_body_v1")
            rocket, env = build_simulation(cfg)
            result = summarize_flight(run_simulation(rocket, env, cfg.flight))
            self.assertTrue(result["landed"])

    def test_live_su2_solve_and_6dof_flight(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
            options = Su2Options(mach=[0.05, 0.3], level="standard", iterations=1500)
            solved = Su2Job(root / "su2-run").solve(design, options)
            self.assertEqual(
                solved.design.step_airframe.sha256,
                hashlib.sha256((EXAMPLES / "rocket.step").read_bytes()).hexdigest(),
            )
            self.assertEqual(len(solved.design.su2_drag.samples), 2)
            portable = validate_design_file(solved.design.model_dump_json())
            cfg, report = compile_design(portable)
            self.assertEqual(report["aerodynamics"]["model"], "su2_rans_sa_v1")
            rocket, env = build_simulation(cfg)
            summary = summarize_flight(run_simulation(rocket, env, cfg.flight))
            self.assertTrue(summary["landed"])
            self.assertGreater(summary["apogee_agl_m"], 50)

    def test_live_transonic_supersonic_wedge_fin_solve(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
            options = Su2Options(
                mach=[0.8, 1.05, 1.8],
                level="preview",
                iterations=1500,
                fin_section="double_wedge",
            )
            solved = Su2Job(root / "su2-supersonic").solve(design, options)
            table = solved.design.su2_drag
            self.assertEqual(table.fin_section, "double_wedge")
            self.assertEqual(len(table.surfaces), 3)
            for sample in table.samples:
                self.assertIsNotNone(sample.cd_pressure)
                self.assertIsNotNone(sample.skin_friction)
                self.assertGreater(sample.cd_pressure, 0.05)
                self.assertGreater(sample.skin_friction, 0.15)
            # Transonic wave drag peak at M=1.05 exceeds subsonic M=0.80 pressure drag.
            self.assertGreater(
                table.samples[1].cd_pressure, table.samples[0].cd_pressure
            )


if __name__ == "__main__":
    unittest.main()
