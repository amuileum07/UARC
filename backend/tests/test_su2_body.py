"""Wall-layer meshing, pressure accounting and portable SU2 results."""

import json
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from app.design_files import validate_design_file
from app.schemas import Su2Drag, Su2Options, Su2Sample
from app.schemas.aerodynamics import DragSurface
from app.su2 import (
    case_config,
    combine_body_pressure,
    exterior,
    read_breakdown,
    read_history,
)
from app.su2_body import body_grid, read_body_surface, write_body_mesh
from app.su2_drag import Su2Function, friction_drag, geometry_hash, su2_report
from scripts.validate_su2_layers import summary


class BodyLayerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shape = {
            "length": 1.0,
            "radius": 0.05,
            "count": 3,
            "nose": [[0, 0], [0.2, 0.05]],
            "body": [[0.2, 0.05], [0.8, 0.05], [1.0, 0.025]],
        }

    def test_wall_spacing_and_conformal_wake(self):
        for base in (0.05, 0.025):
            self.shape["body"][-1][-1] = base
            previous = math.inf
            for level in ("preview", "standard", "fine"):
                p, cells, walls = body_grid(self.shape, level, 1.2)
                self.assertEqual(len(p), len(np.unique(p, axis=0)))
                self.assertEqual(set(walls), {"axis", "farfield", "rocket"})
                self.assertTrue(np.all(p[walls["axis"], 1] == 0))
                v = np.roll(p[cells], -1, axis=1) - p[cells]
                w = np.roll(v, -1, axis=1)
                self.assertTrue(
                    np.all(v[..., 0] * w[..., 1] - v[..., 1] * w[..., 0] > 0)
                )
                # The interface is internal. Only the declared edges occur once.
                if level == "preview":
                    sides = Counter(
                        tuple(sorted((a, b)))
                        for a, b in zip(
                            cells.flat, np.roll(cells, -1, axis=1).flat, strict=True
                        )
                    )
                    external = Counter(
                        tuple(sorted(edge))
                        for edges in walls.values()
                        for edge in edges
                    )
                    self.assertEqual(
                        {k for k, v in sides.items() if v == 1}, set(external)
                    )
                    self.assertEqual(max(sides.values()), 2)
                    self.assertEqual(max(external.values()), 1)
                radial = min(p[(p[:, 0] == 1) & (p[:, 1] > base), 1]) - base
                axial = min(p[p[:, 0] > 1, 0]) - 1
                self.assertTrue(0 < radial < previous)
                self.assertLessEqual(radial, 1.2e-6)
                self.assertLess(axial, 6 * radial)
                previous = radial
        path = self.root / "flow.su2"
        n = write_body_mesh(
            path,
            self.shape,
            Su2Options(level="fine", mach=[0.9, 1.2], body_layers="SA"),
        )
        self.assertEqual(n, len(cells))
        self.assertTrue(path.read_text().startswith(f"NDIME= 2\nNELEM= {n}\n"))

    def test_independent_models_and_residual_columns(self):
        self.assertNotIn("body_layers", Su2Options().model_dump())
        with self.assertRaises(ValidationError):
            Su2Options(body_layers="unknown")
        self.assertIn(
            "CONV_NUM_METHOD_FLOW= ROE", case_config(self.shape, 0.05, 1500)[1]
        )
        self.assertIn(
            "CONV_NUM_METHOD_FLOW= LMROE",
            case_config(self.shape, 0.05, 4500, axis_model="SST")[1],
        )
        _, old = case_config(self.shape, 0.9, 4500)
        self.assertNotIn("AXISYMMETRIC", old)
        self.assertNotIn("fins, base", old)
        _, sector = case_config(self.shape, 0.9, 4500, split_walls=True)
        self.assertIn("MARKER_MONITORING= ( rocket, fins, base )", sector)
        self.assertIn("KIND_TURB_MODEL= SA", sector)
        for model in ("SA", "SST"):
            _, cfg = case_config(self.shape, 0.9, 4500, axis_model=model)
            self.assertIn(f"KIND_TURB_MODEL= {model}", cfg)
            self.assertIn("AXISYMMETRIC= YES", cfg)
            self.assertIn("MARKER_SYM= ( axis )", cfg)
            self.assertIn("SURFACE_PARAVIEW_ASCII", cfg)
            area = float(
                next(x for x in cfg.splitlines() if x.startswith("REF_AREA")).split(
                    "="
                )[1]
            )
            self.assertAlmostEqual(area, math.pi * 0.05**2)
        with self.assertRaises(ValueError):
            case_config(self.shape, 0.9, 4500, axis_model="SA", split_walls=True)
        for mach in (0.05, 0.3, 0.9):
            sections = {
                case_config(
                    {**self.shape, "fin_section": section},
                    mach,
                    4500,
                    axis_model="SST",
                )[1]
                for section in ("square", "double_wedge", "hexagonal")
            }
            self.assertEqual(len(sections), 1, mach)
        csv = self.root / "history.csv"
        csv.write_text(
            "Inner_Iter,CD,rms[Rho],rms[RhoU],rms[RhoV],rms[RhoE],rms[k],rms[w]\n"
            + "".join(
                f"{i},0.34,{-6 if i > 50 else -2},-4,-4,-4,-4,-4\n" for i in range(300)
            )
        )
        self.assertEqual(read_history(csv, 0.9, 1e6, axis_model="SST").iterations, 300)
        for other in (None, "SA"):
            with self.assertRaises(ValueError):
                read_history(csv, 0.9, 1e6, axis_model=other)
        csv.write_text(csv.read_text().replace(",-4\n", ",nan\n"))
        with self.assertRaises(ValueError):
            read_history(csv, 0.9, 1e6, axis_model="SST")

    def wall_file(self, y="1", pressure="0.2"):
        path = self.root / "surface.vtk"
        path.write_text(f"""POINTS 5 double
0 0 0  0.2 0.05 0  1 0.025 0  1 0.0125 0  1 0 0
CELLS 4 12
SCALARS Pressure_Coefficient double
LOOKUP_TABLE default
0.2 0.2 {pressure} {pressure} {pressure}
SCALARS Y_Plus double
LOOKUP_TABLE default
0 {y} 1 1 0
""")
        return path

    def test_disk_sign_area_and_quality_gate(self):
        # Uniform Cp closes to zero on the body. Disk area ratio is 1/4.
        cd, y = read_body_surface(self.wall_file(), self.shape, 0)
        self.assertAlmostEqual(cd, -0.05)
        self.assertEqual(y, 1)
        for y in ("nan", "-1", "5", "inf"):
            with self.assertRaises(ValueError):
                read_body_surface(self.wall_file(y), self.shape, 0)
        with self.assertRaises(ValueError):
            read_body_surface(self.wall_file(), self.shape, 0.1)
        with self.assertRaises(ValueError):
            read_body_surface(self.wall_file(pressure="nan"), self.shape, 0)

    def test_pressure_replacement_and_persistence(self):
        sector = self.root / "sector"
        sector.mkdir()

        def forces(p, v):
            return f"Total CD: 0 | Pressure: {p} | Friction: {v}\n"

        split = sector / "forces_breakdown.dat"
        split.write_text(
            forces(0.32, 0.01)
            + "".join(
                f"Surface name: {name}\n" + forces(p, 0)
                for name, p in (("rocket", 0.1), ("fins", 0.07), ("base", 0.15))
            )
        )
        self.wall_file()
        (self.root / "forces_breakdown.dat").write_text(forces(0, 0.012))
        example = Path(__file__).resolve().parents[2] / "examples" / "rocket.uarc"
        design = validate_design_file(example.read_bytes())
        shape = exterior(design)
        surfaces = [DragSurface.model_validate(x) for x in shape["surfaces"]]
        area = math.pi * shape["radius"] ** 2
        rows = []
        for mach in (0.9, 1.2):
            common = dict(
                mach=mach,
                reynolds_diameter=1e6,
                iterations=600,
                cd_range=1e-6,
                log_rms_density=-6,
                residual_drop=3,
            )
            skin = friction_drag(surfaces, area, mach, 1e6)
            old = Su2Sample(
                **common, cd=0.32 + skin, cd_pressure=0.32, skin_friction=skin
            )
            body = Su2Sample(**common, cd=0.012)
            row = combine_body_pressure(self.shape, old, sector, body, self.root)
            self.assertAlmostEqual(row.cd, 0.07 + skin)
            self.assertAlmostEqual(row.body_solution.base_cd, -0.05)
            self.assertEqual(row.body_solution.original_base_cd, 0.15)
            rows.append(row)
        table = Su2Drag(
            model="su2_rans_body_v1",
            body_layers="SST",
            body_mesh_sha256="a" * 64,
            body_cells=10000,
            step_sha256=design.step_airframe.sha256,
            geometry_sha256=geometry_hash(design),
            mesh_sha256="b" * 64,
            solver_version="8.6.0",
            gmsh_version="5.0.0",
            min_sicn=0.08,
            level="preview",
            reference_area_m2=area,
            sectors=8,
            nodes=1000,
            cells=4000,
            surfaces=surfaces,
            samples=rows,
        )
        saved = design.model_copy(update={"su2_drag": table, "automatic_drag": None})
        loaded = validate_design_file(saved.model_dump_json())
        self.assertEqual(loaded.su2_drag, table)
        self.assertAlmostEqual(Su2Function(table)(0, 0, 0.9, 1e6, 0, 0, 0), rows[0].cd)
        notes = " ".join(su2_report(loaded).notes)
        self.assertIn("RANS-SST", notes)
        self.assertIn("NACA RM L53I01", notes)
        for field, value in (
            ("model", "su2_rans_sa_v1"),
            ("body_layers", "off"),
            ("body_mesh_sha256", None),
        ):
            with self.assertRaises(ValidationError):
                Su2Drag.model_validate({**table.model_dump(), field: value})
        for field, value in (
            ("max_y_plus", 5),
            ("residual_drop", 1),
            ("cd_range", 0.01),
            ("pressure_cd", 0.3),
        ):
            data = table.model_dump()
            data["samples"][0]["body_solution"][field] = value
            with self.assertRaises(ValidationError):
                Su2Drag.model_validate(data)
        with self.assertRaises(ValueError):
            combine_body_pressure(
                self.shape,
                old,
                sector,
                body.model_copy(update={"mach": 0.9}),
                self.root,
            )
        split.write_text(split.read_text().replace("Pressure: 0.15", "Pressure: 0.19"))
        with self.assertRaises(ValueError):
            combine_body_pressure(self.shape, old, sector, body, self.root)
        with self.assertRaises(ValueError):
            read_breakdown(split, "missing")


class LayerAuditTests(unittest.TestCase):
    def test_comparisons_use_only_matched_points_and_the_correct_observable(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "validation"
            / "su2_layers_audit.json"
        )
        data = json.loads(path.read_bytes())
        stats = summary(data["total_cd"], data["edge_cp"])
        self.assertEqual(stats, data["summary"])
        for vehicle in data["total_cd"] + data["edge_cp"]:
            for row in vehicle["rows"]:
                for model in ("SA", "SST"):
                    self.assertLess(row["diagnostics"][model]["max_y_plus"], 5)
        for ports in data["edge_cp"]:
            matched = [row for row in ports["rows"] if row["cp"]["3d"] is not None]
            group = stats["edge_cp_" + ports["configuration"]]
            self.assertEqual(group["matched"], len(matched))
            self.assertNotIn("mape_pct", group["SST"])
            self.assertAlmostEqual(
                group["SST"]["mae"],
                sum(abs(r["cp"]["SST"] - r["measured_cp"]) for r in matched)
                / len(matched),
            )
        self.assertEqual(stats["preview_square"]["matched"], 6)
        self.assertEqual(stats["preview_boattail"]["matched"], 12)
