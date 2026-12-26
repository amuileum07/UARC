"""Reproducible offline high-speed SU2 CFD validation & benchmark audit.

Run from backend/ with OCP and Gmsh (SU2 is downloaded when absent):
    python scripts/validate_su2_highspeed.py --output ../docs/validation/su2_highspeed_audit.json

Executes the real UARC STEP-import, Gmsh 3D sector meshing, SU2 8.x RANS-SA
pressure solver, and NACA-793 / Barrowman compressible turbulent skin-friction
decomposition across four primary validation benchmarks:
1. Canonical conical + double-wedge rocket (examples/rocket.uarc, Mach 0.05-3.00)
   vs UARC compressible_v1 (NASA SP-3004 cone + NACA TN 1371 wedge + Fleeman base),
   fin-section comparison (double_wedge, hexagonal, square), and 3-level mesh study.
2. NACA RM A53D02 (James & Carros, 1953) 1:1 free-flight ogive-cylinder-fin rocket
   (Mach 0.60-2.91, beveled hexagonal vs blunt square fin leading-edge wave drag).
3. NACA RM L53K17 (Stoney, 1954) & NACA RM A52H28 (Perkins & Jorgensen, 1952)
   fineness-3 nose transonic/supersonic wave-drag hierarchy (conical, parabolic,
   lvhaack, vonkarman, ogive at flight-scale Re_L ~ 1e7, Mach 0.80-1.96).
4. RASAero II Users Manual Example Rocket 1 (LOC/Precision Caliber ISP, Mach 0.2-1.2)
   and NASA TN D-4013 / D-4014 + RASAero II ARCAS-Long sounding-rocket surrogate
   (Mach 0.60-2.96).
"""

import argparse
import csv
import hashlib
import json
import math
import tempfile
from io import BytesIO
from pathlib import Path

from app.aerodynamics import drag_coefficients
from app.design import compile_design
from app.design_files import validate_design_file
from app.importers.step_rocket import import_step_rocket
from app.schemas import RocketDesign, StepAirframe, Su2Options
from app.schemas.aerodynamics import FinSection
from app.schemas.design import BodyTubeDesign, SurfaceDesign
from app.schemas.rocket import NoseConeConfig, TrapezoidalFinsConfig
from app.su2 import Su2Job

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = REPO / "examples"


def _build_ogive_fin_step_mm(
    *,
    radius_mm: float,
    tube_len_mm: float,
    nose_len_mm: float,
    fin_count: int,
    root_chord_mm: float,
    tip_chord_mm: float,
    span_mm: float,
    sweep_mm: float,
    te_from_base_mm: float,
    t_root_mm: float,
    t_tip_mm: float,
    fin_section: FinSection,
) -> bytes:
    """Build an exact B-Rep STEP assembly in mm for end-to-end STEP import tests."""
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakePrism,
        BRepPrimAPI_MakeRevol,
    )
    from OCP.collections import Array1_gp_Pnt
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    rho = (radius_mm**2 + nose_len_mm**2) / (2.0 * radius_mm)
    points = Array1_gp_Pnt(1, 25)
    for idx in range(25):
        z_local = nose_len_mm * idx / 24.0
        r_local = max(0.0, math.sqrt(rho**2 - z_local**2) + radius_mm - rho)
        points.SetValue(idx + 1, gp_Pnt(r_local, 0.0, z_local))
    arc = GeomAPI_PointsToBSpline(points).Curve()
    origin = gp_Pnt(0.0, 0.0, 0.0)
    base = gp_Pnt(radius_mm, 0.0, 0.0)
    tip = gp_Pnt(0.0, 0.0, nose_len_mm)
    wire = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(origin, base).Edge(),
        BRepBuilderAPI_MakeEdge(arc).Edge(),
        BRepBuilderAPI_MakeEdge(tip, origin).Edge(),
    ).Wire()
    nose = BRepPrimAPI_MakeRevol(
        BRepBuilderAPI_MakeFace(wire).Face(),
        gp_Ax1(origin, gp_Dir(0.0, 0.0, 1.0)),
    ).Shape()
    shift = gp_Trsf()
    shift.SetTranslation(gp_Vec(0.0, 0.0, tube_len_mm))
    nose = BRepBuilderAPI_Transform(nose, shift, True).Shape()
    tube = BRepPrimAPI_MakeCylinder(radius_mm, tube_len_mm).Shape()

    z_le_root = te_from_base_mm + root_chord_mm
    z_le_tip = z_le_root - sweep_mm
    z_te_tip = z_le_tip - tip_chord_mm

    def section_wire(x_r: float, z0: float, z1: float, half_t: float):
        poly = BRepBuilderAPI_MakePolygon()
        chord = z1 - z0
        if fin_section == "hexagonal":
            za, zb = z0 + 0.25 * chord, z1 - 0.25 * chord
            ring = [
                (x_r, 0.0, z0),
                (x_r, -half_t, za),
                (x_r, -half_t, zb),
                (x_r, 0.0, z1),
                (x_r, half_t, zb),
                (x_r, half_t, za),
            ]
        else:
            zm = 0.5 * (z0 + z1)
            ring = [
                (x_r, 0.0, z0),
                (x_r, -half_t, zm),
                (x_r, 0.0, z1),
                (x_r, half_t, zm),
            ]
        for px, py, pz in ring:
            poly.Add(gp_Pnt(px, py, pz))
        poly.Close()
        return poly.Wire()

    r_in = radius_mm * 0.95
    r_tip = radius_mm + span_mm
    if fin_section == "square":
        half_mean = 0.25 * (t_root_mm + t_tip_mm)
        poly = BRepBuilderAPI_MakePolygon()
        for rx, rz in [
            (r_in, te_from_base_mm),
            (r_tip, z_te_tip),
            (r_tip, z_le_tip),
            (r_in, z_le_root),
        ]:
            poly.Add(gp_Pnt(rx, -half_mean, rz))
        poly.Close()
        fin0 = BRepPrimAPI_MakePrism(
            BRepBuilderAPI_MakeFace(poly.Wire()).Face(),
            gp_Vec(0.0, 2.0 * half_mean, 0.0),
        ).Shape()
    else:
        loft = BRepOffsetAPI_ThruSections(True, True)
        loft.AddWire(section_wire(r_in, te_from_base_mm, z_le_root, 0.5 * t_root_mm))
        loft.AddWire(section_wire(r_tip, z_te_tip, z_le_tip, 0.5 * t_tip_mm))
        loft.Build()
        fin0 = loft.Shape()

    parts = [tube, nose]
    for idx in range(fin_count):
        rot = gp_Trsf()
        rot.SetRotation(
            gp_Ax1(gp_Pnt(), gp_Dir(0.0, 0.0, 1.0)), 2.0 * math.pi * idx / fin_count
        )
        parts.append(BRepBuilderAPI_Transform(fin0, rot, True).Shape())

    writer = STEPControl_Writer()
    for part in parts:
        if writer.Transfer(part, STEPControl_AsIs) != IFSelect_RetDone:
            raise RuntimeError("STEP transfer failed.")
    buffer = BytesIO()
    if writer.WriteStream(buffer) != IFSelect_RetDone:
        raise RuntimeError("STEP write failed.")
    return buffer.getvalue()


def _synthetic_airframe_design(
    template: RocketDesign,
    *,
    name: str,
    radius_m: float,
    tube_length_m: float,
    nose_kind: str,
    nose_length_m: float,
    fin_count: int,
    root_chord_m: float,
    tip_chord_m: float,
    span_m: float,
    sweep_length_m: float,
    fin_position_m: float,
    fin_thickness_m: float,
    fin_section: FinSection,
) -> RocketDesign:
    """Create a validated RocketDesign with synthetic STEP provenance for CFD."""
    tag = hashlib.sha256(name.encode("utf-8")).hexdigest()
    wall = min(0.002, 0.1 * radius_m)
    return template.model_copy(
        deep=True,
        update={
            "name": name,
            "motor": None,
            "tanks": [],
            "automatic_drag": None,
            "su2_drag": None,
            "component_drag": [],
            "step_airframe": StepAirframe(
                filename=f"{name}.step",
                sha256=tag,
                axis=(0.0, 0.0, 1.0),
                origin_m=(0.0, 0.0, 0.0),
                nose_error_fraction=0.0,
                component_solids={"body-1": [1], "nose": [2], "fins-1": [3, 4, 5, 6]},
                excluded_solids=[],
                notes=[f"Validation benchmark geometry: {name}"],
            ),
            "components": [
                BodyTubeDesign(
                    id="body-1",
                    name="Body Tube",
                    material="body_stock",
                    position=0.0,
                    length=tube_length_m,
                    outer_radius=radius_m,
                    thickness=wall,
                ),
                SurfaceDesign(
                    id="nose",
                    name="Nose Cone",
                    material="body_stock",
                    thickness=wall,
                    surface=NoseConeConfig(
                        position=tube_length_m + nose_length_m,
                        rocket_radius=radius_m,
                        base_radius=radius_m,
                        length=nose_length_m,
                        kind=nose_kind,
                    ),
                ),
                SurfaceDesign(
                    id="fins-1",
                    name="Fins",
                    material="fin_stock",
                    thickness=fin_thickness_m,
                    fin_section=None if fin_section == "square" else fin_section,
                    surface=TrapezoidalFinsConfig(
                        position=fin_position_m,
                        rocket_radius=radius_m,
                        n=fin_count,
                        root_chord=root_chord_m,
                        tip_chord=tip_chord_m,
                        span=span_m,
                        sweep_length=sweep_length_m,
                    ),
                ),
            ],
        },
    )


def _solve_table(
    root: Path,
    tag: str,
    design: RocketDesign,
    mach: list[float],
    *,
    level: str = "standard",
    fin_section: FinSection | None = None,
    iterations: int = 1500,
):
    print(f"[SU2] Running {tag} ({level}, fin={fin_section}, M={mach}) ...", flush=True)
    result = Su2Job(root / tag).solve(
        design,
        Su2Options(
            mach=mach,
            level=level,
            iterations=iterations,
            fin_section=fin_section,
        ),
    )
    table = result.design.su2_drag
    aero = {
        round(s.mach, 4): s for s in (result.mass_properties.aerodynamics.samples or [])
    }
    print(
        f"      -> Done {tag}: cells={table.cells}, "
        f"Cd={[round(s.cd, 4) for s in table.samples]}",
        flush=True,
    )
    return result, aero


def pillar1_canonical_rocket(root: Path) -> dict:
    design = validate_design_file((EXAMPLES / "rocket.uarc").read_bytes())
    compiled_cfg, _ = compile_design(design)
    comp_geom = compiled_cfg.rocket.automatic_drag

    mach_wedge = [0.05, 0.30, 0.60, 0.80, 0.95, 1.05, 1.20, 1.50, 2.00, 2.50, 3.00]
    mach_other = [0.30, 0.80, 1.05, 1.20, 1.50, 2.00, 2.50]

    wedge_res, _ = _solve_table(
        root, "p1_double_wedge_std", design, mach_wedge, fin_section="double_wedge"
    )
    hex_res, _ = _solve_table(
        root, "p1_hexagonal_std", design, mach_other, fin_section="hexagonal"
    )
    sq_res, _ = _solve_table(
        root, "p1_square_std", design, mach_other, fin_section="square"
    )

    mach_mesh = [0.30, 1.05, 1.50, 2.50]
    prev_res, _ = _solve_table(
        root,
        "p1_double_wedge_preview",
        design,
        mach_mesh,
        level="preview",
        fin_section="double_wedge",
    )
    fine_res, _ = _solve_table(
        root,
        "p1_double_wedge_fine",
        design,
        mach_mesh,
        level="fine",
        fin_section="double_wedge",
    )

    def summarize(res):
        rows = []
        for s in res.design.su2_drag.samples:
            comp = drag_coefficients(comp_geom, s.mach, s.reynolds_diameter)
            rows.append(
                {
                    "mach": s.mach,
                    "reynolds_diameter": round(s.reynolds_diameter, 1),
                    "su2_cd": round(s.cd, 5),
                    "su2_cd_pressure": round(s.cd_pressure, 5),
                    "su2_skin_friction": round(s.skin_friction, 5),
                    "compressible_v1_cd_off": round(comp.total_off, 5),
                    "compressible_v1_pressure": round(
                        comp.nose_pressure + comp.fin_pressure + comp.base_off, 5
                    ),
                    "compressible_v1_friction_plus_form": round(
                        comp.skin_friction + comp.form, 5
                    ),
                    "diff_vs_compressible_v1_pct": round(
                        100.0 * (s.cd / comp.total_off - 1.0), 2
                    ),
                    "iterations": s.iterations,
                    "log_rms_density": round(s.log_rms_density, 3),
                    "cd_range": round(s.cd_range, 6),
                }
            )
        return {
            "cells": res.design.su2_drag.cells,
            "nodes": res.design.su2_drag.nodes,
            "min_sicn": round(res.design.su2_drag.min_sicn, 6),
            "samples": rows,
        }

    std_by_m = {round(s.mach, 3): s for s in wedge_res.design.su2_drag.samples}
    prev_by_m = {round(s.mach, 3): s for s in prev_res.design.su2_drag.samples}
    fine_by_m = {round(s.mach, 3): s for s in fine_res.design.su2_drag.samples}
    mesh_rows = []
    for m in mach_mesh:
        sp, ss, sf = prev_by_m[m], std_by_m[m], fine_by_m[m]
        mesh_rows.append(
            {
                "mach": m,
                "preview_cd": round(sp.cd, 5),
                "standard_cd": round(ss.cd, 5),
                "fine_cd": round(sf.cd, 5),
                "standard_vs_fine_pct": round(100.0 * (ss.cd / sf.cd - 1.0), 2),
                "preview_vs_fine_pct": round(100.0 * (sp.cd / sf.cd - 1.0), 2),
            }
        )

    return {
        "geometry": "examples/rocket.uarc (D=50 mm, L=800 mm, L/D=16, L_N/D=4 conical, 4 fins t=2 mm)",
        "double_wedge_standard": summarize(wedge_res),
        "hexagonal_standard": summarize(hex_res),
        "square_standard": summarize(sq_res),
        "mesh_sensitivity": {
            "preview_cells": prev_res.design.su2_drag.cells,
            "standard_cells": wedge_res.design.su2_drag.cells,
            "fine_cells": fine_res.design.su2_drag.cells,
            "comparison": mesh_rows,
        },
    }


def pillar2_naca_rm_a53d02(root: Path, template: RocketDesign) -> dict:
    # Exact 1:1 Table I & Fig. 11/17 free-flight zero-lift drag data (James & Carros, 1953)
    # Body: D=0.250 in (6.35 mm), L=2.50 in (63.5 mm), L_N=1.00 in tangent ogive (rho=4.0625 in),
    # 4 cruciform fins: span=0.125 in (3.175 mm), c_root=0.750 in (19.05 mm), c_tip=0.375 in (9.525 mm),
    # unswept TE, t/c=0.04 (t_root=0.762 mm, t_tip=0.381 mm).
    exp_bevel = {
        0.60: {
            "mach_exact": 0.598,
            "re_length_1e6": 0.86,
            "cd_exp": 0.360,
            "bl_regime": "predominantly_laminar",
        },
        0.90: {
            "mach_exact": 0.901,
            "re_length_1e6": 1.28,
            "cd_exp": 0.365,
            "bl_regime": "predominantly_laminar",
        },
        1.06: {
            "mach_exact": 1.060,
            "re_length_1e6": 1.54,
            "cd_exp": 0.536,
            "bl_regime": "transitional_ReT_1.6e6",
        },
        1.32: {
            "mach_exact": 1.320,
            "re_length_1e6": 1.90,
            "cd_exp": 0.514,
            "bl_regime": "transitional_ReT_1.6e6",
        },
        1.58: {
            "mach_exact": 1.580,
            "re_length_1e6": 2.30,
            "cd_exp": 0.453,
            "bl_regime": "transitional_30pct_turbulent",
        },
        1.95: {
            "mach_exact": 1.950,
            "re_length_1e6": 2.90,
            "cd_exp": 0.448,
            "bl_regime": "mixed_45pct_turbulent",
        },
        2.30: {
            "mach_exact": 2.300,
            "re_length_1e6": 3.50,
            "cd_exp": 0.391,
            "bl_regime": "mostly_turbulent_55pct",
        },
        2.56: {
            "mach_exact": 2.560,
            "re_length_1e6": 3.80,
            "cd_exp": 0.380,
            "bl_regime": "mostly_turbulent_60pct",
        },
        2.91: {
            "mach_exact": 2.910,
            "re_length_1e6": 4.30,
            "cd_exp": 0.324,
            "bl_regime": "mostly_turbulent_63pct",
        },
    }
    exp_blunt_fig17 = {
        2.30: {"cd_bevel_exp": 0.391, "cd_blunt_exp": 0.426, "delta_cd_exp": 0.035},
        2.91: {"cd_bevel_exp": 0.324, "cd_blunt_exp": 0.344, "delta_cd_exp": 0.020},
    }

    clean_tmpl = template.model_copy(
        deep=True,
        update={
            "motor": None,
            "components": [
                c
                for c in template.components
                if c.component_type not in ("mass", "parachute")
            ],
        },
    )
    bevel_step = root / "naca_rm_a53d02_hexagonal.step"
    bevel_step.write_bytes(
        _build_ogive_fin_step_mm(
            radius_mm=3.175,
            tube_len_mm=38.1,
            nose_len_mm=25.4,
            fin_count=4,
            root_chord_mm=19.05,
            tip_chord_mm=9.525,
            span_mm=3.175,
            sweep_mm=9.525,
            te_from_base_mm=0.1,
            t_root_mm=0.762,
            t_tip_mm=0.381,
            fin_section="hexagonal",
        )
    )
    blunt_step = root / "naca_rm_a53d02_square.step"
    blunt_step.write_bytes(
        _build_ogive_fin_step_mm(
            radius_mm=3.175,
            tube_len_mm=38.1,
            nose_len_mm=25.4,
            fin_count=4,
            root_chord_mm=19.05,
            tip_chord_mm=9.525,
            span_mm=3.175,
            sweep_mm=9.525,
            te_from_base_mm=0.1,
            t_root_mm=0.762,
            t_tip_mm=0.381,
            fin_section="square",
        )
    )

    bevel_imp = import_step_rocket(clean_tmpl, bevel_step)
    blunt_imp = import_step_rocket(clean_tmpl, blunt_step)
    bevel_fin = next(c for c in bevel_imp.design.components if c.id == "fins-1")
    blunt_fin = next(c for c in blunt_imp.design.components if c.id == "fins-1")

    bevel_machs = sorted(exp_bevel)
    bevel_res, _ = _solve_table(root, "p2_a53d02_bevel", bevel_imp.design, bevel_machs)
    blunt_machs = [1.32, 1.95, 2.30, 2.91]
    blunt_res, _ = _solve_table(root, "p2_a53d02_blunt", blunt_imp.design, blunt_machs)

    bevel_rows = []
    bevel_map = {}
    for s in bevel_res.design.su2_drag.samples:
        ref = exp_bevel[round(s.mach, 2)]
        re_length_su2 = s.reynolds_diameter * 10.0 / 1e6
        row = {
            "mach": s.mach,
            "mach_experiment": ref["mach_exact"],
            "re_length_su2_1e6": round(re_length_su2, 2),
            "re_length_exp_1e6": ref["re_length_1e6"],
            "boundary_layer_experiment": ref["bl_regime"],
            "exp_cd": ref["cd_exp"],
            "uarc_su2_cd_fully_turbulent": round(s.cd, 4),
            "uarc_su2_cd_pressure": round(s.cd_pressure, 4),
            "uarc_su2_skin_friction": round(s.skin_friction, 4),
            "delta_cd": round(s.cd - ref["cd_exp"], 4),
            "relative_diff_pct": round(100.0 * (s.cd / ref["cd_exp"] - 1.0), 2),
        }
        bevel_rows.append(row)
        bevel_map[round(s.mach, 2)] = s

    fin_edge_rows = []
    for s_blunt in blunt_res.design.su2_drag.samples:
        m = round(s_blunt.mach, 2)
        s_bev = bevel_map[m]
        fig17 = exp_blunt_fig17.get(m)
        fin_edge_rows.append(
            {
                "mach": m,
                "uarc_bevel_cd": round(s_bev.cd, 4),
                "uarc_blunt_cd": round(s_blunt.cd, 4),
                "uarc_delta_cd_blunt_minus_bevel": round(s_blunt.cd - s_bev.cd, 4),
                "fig17_exp_delta_cd": fig17["delta_cd_exp"] if fig17 else None,
            }
        )

    return {
        "source": "NACA RM A53D02 (James & Carros, 1953), Ames Supersonic Free-Flight Wind Tunnel",
        "geometry": "1:1 scale STEP (D=6.35 mm, L=63.5 mm, L_N/D=4 tangent ogive, 4 fins t/c=0.04)",
        "step_auto_detected_bevel_section": bevel_fin.fin_section,
        "step_auto_detected_blunt_section": blunt_fin.fin_section or "square",
        "experimental_uncertainty_pct": 3.0,
        "transition_note": (
            "Figs. 7 & 15 report natural boundary-layer transition at Re_T ~ 1.6e6 on the "
            "2.5-inch model: predominantly laminar for M <= 1.32 (explaining lower measured "
            "skin friction than UARC's fully turbulent model) and >55-63% turbulent for M >= 2.30."
        ),
        "beveled_fin_mach_sweep": bevel_rows,
        "fig17_blunt_vs_bevel_leading_edge": fin_edge_rows,
    }


def _isolated_nose_pressure_cd(
    folder: Path,
    case_index: int,
    mach: float,
    nose_len_m: float,
    radius_m: float,
    sectors: int,
) -> float:
    """Integrate isolated forebody (x <= nose_len_m) pressure Cd from SU2 surface.csv."""
    p_inf = 101325.0
    q_inf = 0.5 * 1.4 * p_inf * mach * mach
    ref_sector = math.pi * radius_m**2 / sectors
    coords: dict[int, tuple[float, float, float]] = {}
    elems: list[list[int]] = []
    lines = (folder / "flow.su2").read_text(encoding="ascii").splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if line.startswith("NPOIN="):
            npoin = int(line.split("=")[1].strip().split()[0])
            for j in range(1, npoin + 1):
                parts = lines[idx + j].split()
                pid = int(parts[3]) if len(parts) >= 4 else j - 1
                coords[pid] = (float(parts[0]), float(parts[1]), float(parts[2]))
            idx += npoin
        elif line.startswith("MARKER_TAG=") and line.split("=")[1].strip() == "rocket":
            nelem = int(lines[idx + 1].split("=")[1].strip())
            for j in range(2, 2 + nelem):
                elems.append([int(v) for v in lines[idx + j].split()][1:])
            idx += 1 + nelem
        idx += 1
    surf_csv = next((folder / f"case-{case_index:02d}").glob("surface*.csv"))
    nodal: dict[int, float] = {}
    with surf_csv.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle, skipinitialspace=True):
            clean = {
                (k or "").replace('"', "").strip(): (v or "").strip()
                for k, v in row.items()
            }
            pid = int(clean["PointID"])
            rho = float(clean["Density"])
            mx = float(clean["Momentum_x"])
            my = float(clean["Momentum_y"])
            mz = float(clean["Momentum_z"])
            energy = float(clean["Energy"])
            pressure = 0.4 * (energy - 0.5 * (mx * mx + my * my + mz * mz) / rho)
            nodal[pid] = (pressure - p_inf) / q_inf
    cd_nose = 0.0
    for p0, p1, p2 in elems:
        c0, c1, c2 = coords[p0], coords[p1], coords[p2]
        xc = (c0[0] + c1[0] + c2[0]) / 3.0
        ym = (c0[1] + c1[1] + c2[1]) / 3.0
        zm = (c0[2] + c1[2] + c2[2]) / 3.0
        if xc <= nose_len_m + 1e-4 and math.hypot(ym, zm) <= radius_m + 1e-4:
            ux, uy, uz = c1[0] - c0[0], c1[1] - c0[1], c1[2] - c0[2]
            vx, vy, vz = c2[0] - c0[0], c2[1] - c0[1], c2[2] - c0[2]
            nx = 0.5 * (uy * vz - uz * vy)
            ny = 0.5 * (uz * vx - ux * vz)
            nz = 0.5 * (ux * vy - uy * vx)
            n_in_x = -nx if (ny * ym + nz * zm) > 0 else nx
            cp = (nodal[p0] + nodal[p1] + nodal[p2]) / 3.0
            cd_nose += cp * n_in_x / ref_sector
    return cd_nose


def pillar3_naca_nose_wave_drag(root: Path, template: RocketDesign) -> dict:
    # NACA RM L53K17 (Stoney, 1954, Fig. 5, Re_L = 8-15e6) & NACA RM A52H28 (M=1.44, 1.96)
    # Measured nose pressure drag Cd_nose_p for L_N/D = 3.0:
    exp_nose_cp = {
        1.05: {
            "conical": 0.163,
            "parabolic": 0.088,
            "lvhaack": 0.070,
            "vonkarman": 0.068,
        },
        1.20: {
            "conical": 0.144,
            "parabolic": 0.111,
            "lvhaack": 0.106,
            "vonkarman": 0.084,
        },
        1.44: {"conical": 0.118, "lvhaack": 0.115, "vonkarman": 0.090},
        1.96: {"conical": 0.103, "lvhaack": 0.110, "vonkarman": 0.083},
    }
    machs = [0.80, 1.05, 1.20, 1.44, 1.96]
    kinds = ("conical", "parabolic", "ogive", "lvhaack", "vonkarman")
    pressure_by_kind: dict[str, dict[float, float]] = {}
    nose_cp_by_kind: dict[str, dict[float, float]] = {}
    total_by_kind: dict[str, dict[float, float]] = {}

    for kind in kinds:
        design = _synthetic_airframe_design(
            template,
            name=f"l53k17_{kind}",
            radius_m=0.025,
            tube_length_m=0.30,
            nose_kind=kind,
            nose_length_m=0.15,
            fin_count=4,
            root_chord_m=0.06,
            tip_chord_m=0.03,
            span_m=0.025,
            sweep_length_m=0.015,
            fin_position_m=0.065,
            fin_thickness_m=0.001,
            fin_section="double_wedge",
        )
        tag = f"p3_nose_{kind}"
        res, _ = _solve_table(root, tag, design, machs, fin_section="double_wedge")
        pressure_by_kind[kind] = {
            round(s.mach, 2): s.cd_pressure for s in res.design.su2_drag.samples
        }
        nose_cp_by_kind[kind] = {
            round(s.mach, 2): _isolated_nose_pressure_cd(
                root / tag, idx, s.mach, 0.15, 0.025, res.design.su2_drag.sectors
            )
            for idx, s in enumerate(res.design.su2_drag.samples, 1)
        }
        total_by_kind[kind] = {
            round(s.mach, 2): s.cd for s in res.design.su2_drag.samples
        }

    comparisons = []
    for m in machs:
        cone_np = nose_cp_by_kind["conical"][m]
        ref = exp_nose_cp.get(m, {})
        row = {
            "mach": m,
            "su2_cd_total_by_nose": {k: round(total_by_kind[k][m], 4) for k in kinds},
            "su2_cd_pressure_by_nose": {
                k: round(pressure_by_kind[k][m], 4) for k in kinds
            },
            "su2_isolated_nose_pressure_cd": {
                k: round(nose_cp_by_kind[k][m], 4) for k in kinds
            },
            "su2_delta_nose_pressure_vs_conical": {
                k: round(nose_cp_by_kind[k][m] - cone_np, 4)
                for k in kinds
                if k != "conical"
            },
        }
        if ref:
            row["naca_exp_nose_pressure_cd"] = ref
            row["naca_exp_delta_nose_pressure_vs_conical"] = {
                k: round(v - ref["conical"], 4)
                for k, v in ref.items()
                if k != "conical"
            }
        comparisons.append(row)

    return {
        "sources": [
            "NACA RM L53K17 (Stoney, 1954), fineness-3 free-flight nose wave drag, Re_L = 8-15e6",
            "NACA RM A52H28 (Perkins & Jorgensen, 1952), fineness-3 wind-tunnel forebody pressure drag",
        ],
        "geometry": "D=50 mm, L_nose=150 mm (L_N/D=3.0), L_tube=300 mm, identical minimal 1 mm double-wedge fins",
        "mach_comparisons": comparisons,
    }


def pillar4_rasaero_and_arcas(root: Path, template: RocketDesign) -> dict:
    # 4A: RASAero II Users Manual Example Rocket 1 (LOC/Precision Caliber ISP, pp. 117-121)
    # Note: RASAero II Fig. 142/145 includes two 0.375 x 0.3438 in rail guides; UARC models the smooth airframe.
    caliber_design = _synthetic_airframe_design(
        template,
        name="rasaero_caliber_isp",
        radius_m=0.03937,
        tube_length_m=1.2192,
        nose_kind="ogive",
        nose_length_m=0.28575,
        fin_count=4,
        root_chord_m=0.2159,
        tip_chord_m=0.01905,
        span_m=0.0889,
        sweep_length_m=0.182372,
        fin_position_m=0.2413,
        fin_thickness_m=0.003175,
        fin_section="hexagonal",
    )
    caliber_ref = {
        0.20: 0.425,
        0.40: 0.450,
        0.60: 0.468,
        0.80: 0.483,
        0.90: 0.535,
        1.05: 0.715,
        1.20: 0.675,
    }
    cal_res, cal_aero = _solve_table(
        root,
        "p4_caliber_isp",
        caliber_design,
        sorted(caliber_ref),
        fin_section="hexagonal",
    )
    cal_rows = []
    for s in cal_res.design.su2_drag.samples:
        m = round(s.mach, 2)
        ras_cd = caliber_ref[m]
        cp_from_base = cal_aero[round(s.mach, 4)].cp_m
        cp_from_tip_in = (1.50495 - cp_from_base) / 0.0254
        cal_rows.append(
            {
                "mach": m,
                "uarc_su2_clean_cd": round(s.cd, 4),
                "uarc_cd_pressure": round(s.cd_pressure, 4),
                "uarc_skin_friction": round(s.skin_friction, 4),
                "rasaero_ii_with_rail_guides_cd": ras_cd,
                "delta_cd_clean_minus_rasaero": round(s.cd - ras_cd, 4),
                "uarc_cp_from_nose_tip_in": round(cp_from_tip_in, 2),
            }
        )

    # 4B: Flush-base cylindrical ARCAS-Long surrogate vs NASA TN D-4013/D-4014 & RASAero II
    arcas_design = _synthetic_airframe_design(
        template,
        name="arcas_long_flush_surrogate",
        radius_m=0.028575,
        tube_length_m=1.08966,
        nose_kind="ogive",
        nose_length_m=0.26924,
        fin_count=4,
        root_chord_m=0.085852,
        tip_chord_m=0.054991,
        span_m=0.055448,
        sweep_length_m=0.045720,
        fin_position_m=0.1010,
        fin_thickness_m=0.003124,
        fin_section="double_wedge",
    )
    arcas_ref = {
        0.60: {"rasaero_cd": 0.353, "nasa_wt_ca": 0.350, "rasaero_cp_pct": 78.0},
        0.80: {"rasaero_cd": 0.362, "nasa_wt_ca": 0.375, "rasaero_cp_pct": 78.0},
        1.05: {"rasaero_cd": 0.607, "nasa_wt_ca": 0.740, "rasaero_cp_pct": 80.2},
        1.20: {"rasaero_cd": 0.607, "nasa_wt_ca": 0.606, "rasaero_cp_pct": 80.8},
        1.80: {"rasaero_cd": 0.450, "nasa_wt_ca": 0.508, "rasaero_cp_pct": 77.0},
        2.30: {"rasaero_cd": 0.378, "nasa_wt_ca": 0.410, "rasaero_cp_pct": 73.2},
        2.96: {"rasaero_cd": 0.326, "nasa_wt_ca": 0.335, "rasaero_cp_pct": 68.8},
    }
    arc_res, arc_aero = _solve_table(
        root,
        "p4_arcas_long",
        arcas_design,
        sorted(arcas_ref),
        fin_section="double_wedge",
    )
    arc_rows = []
    for s in arc_res.design.su2_drag.samples:
        m = round(s.mach, 2)
        ref = arcas_ref[m]
        cp_from_base = arc_aero[round(s.mach, 4)].cp_m
        cp_pct_from_tip = 100.0 * (1.3589 - cp_from_base) / 1.3589
        arc_rows.append(
            {
                "mach": m,
                "uarc_su2_flush_base_cd": round(s.cd, 4),
                "uarc_cd_pressure": round(s.cd_pressure, 4),
                "uarc_skin_friction": round(s.skin_friction, 4),
                "rasaero_ii_boattail_cd": ref["rasaero_cd"],
                "nasa_tn_d4013_d4014_wt_ca": ref["nasa_wt_ca"],
                "diff_vs_rasaero_pct": round(
                    100.0 * (s.cd / ref["rasaero_cd"] - 1.0), 2
                ),
                "diff_vs_nasa_wt_pct": round(
                    100.0 * (s.cd / ref["nasa_wt_ca"] - 1.0), 2
                ),
                "uarc_rocketpy_cp_pct_body": round(cp_pct_from_tip, 1),
                "rasaero_ii_cp_pct_body": ref["rasaero_cp_pct"],
            }
        )

    return {
        "caliber_isp_example_1": {
            "source": "RASAero II Users Manual pp. 117-121, Figs. 140-145 (LOC/Precision Caliber ISP)",
            "rasaero_subsonic_cp_in": 46.25,
            "disclosure": (
                "RASAero II Fig. 145 includes two 0.375 x 0.3438 in rail guides "
                "(adding ~0.04-0.05 parasitic Cd); UARC models the smooth hexagonal-fin airframe."
            ),
            "samples": cal_rows,
        },
        "arcas_long_surrogate": {
            "sources": [
                "NASA TN D-4013 (1967) & NASA TN D-4014 (1967) half-scale ARCAS-Long wind-tunnel data",
                "Rogers & Cooper, RASAero II Comparisons with ARCAS CP and CD Data, Slides 7, 12, 15, 19",
            ],
            "disclosure": (
                "Physical wind-tunnel model and RASAero II input include a 1.81 in (0.80 D) aft boattail "
                "(1.00 D -> 0.65 D, reducing subsonic/supersonic base area by 58%) and 8 fin-anchor brackets. "
                "UARC models a flush cylindrical base of the same total length, nose, and double-wedge fins."
            ),
            "samples": arc_rows,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO / "docs" / "validation" / "su2_highspeed_audit.json",
    )
    args = parser.parse_args()
    template = validate_design_file((EXAMPLES / "design.json").read_bytes())

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        payload = {
            "audit_date": "2026-12-25",
            "model": "su2_rans_sa_v1",
            "architecture": (
                "Gmsh 3D Frontal-Delaunay symmetry-sector mesh (square, double_wedge, hexagonal fins "
                "+ near-wake grading) -> SU2 8.6.0 3D RANS-SA pressure drag decomposition "
                "(forces_breakdown.dat) + NACA-793 / Barrowman recovery-wall compressible turbulent "
                "skin friction evaluated at flight Reynolds number."
            ),
            "baseline_before_upgrade_defects": {
                "failed_convergence_mach_points": [0.60, 0.95, 2.50],
                "missing_turbulent_wall_shear_cd_at_mach_0_30": 0.00026,
                "subsonic_underprediction_vs_compressible_v1_pct": -16.8,
                "supersonic_square_fin_overprediction_at_mach_2_00_pct": 18.8,
            },
            "pillar1_canonical_conical_wedge_rocket": pillar1_canonical_rocket(root),
            "pillar2_naca_rm_a53d02_free_flight": pillar2_naca_rm_a53d02(
                root, template
            ),
            "pillar3_naca_fineness3_nose_wave_drag": pillar3_naca_nose_wave_drag(
                root, template
            ),
            "pillar4_rasaero_ii_and_nasa_arcas": pillar4_rasaero_and_arcas(
                root, template
            ),
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(f"[DONE] Wrote validation audit to {args.output}", flush=True)


if __name__ == "__main__":
    main()
