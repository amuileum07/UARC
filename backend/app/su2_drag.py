"""Portable full-airframe Cd lookup. Replaying an analysis needs no CAD or CFD tools."""

import json
from bisect import bisect_left
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite, pi, sqrt

from app.aerodynamics import _compressible_friction
from app.incidence_drag import axial_drag_factor, incidence_note
from app.schemas.aerodynamics import DragReport, DragSample, DragSurface, Su2Drag
from app.schemas.design import BodyTubeDesign, RocketDesign, SurfaceDesign

TEMPERATURE = 288.15
PRESSURE = 101325.0


def geometry_hash(design: RocketDesign) -> str:
    """Only dimensions that define the external envelope invalidate the CFD."""
    from app.design import resolve_joints

    design, _ = resolve_joints(design)
    shapes = []
    for c in design.components:
        if isinstance(c, BodyTubeDesign):
            shapes.append([c.position, c.length, c.outer_radius])
        elif isinstance(c, SurfaceDesign):
            entry = [
                c.surface.model_dump(mode="json"),
                c.thickness if c.surface.surface_type.endswith("_fins") else None,
            ]
            if c.fin_section not in (None, "square"):
                entry.append(c.fin_section)
            if c.fin_profile is not None:
                entry.append(c.fin_profile.model_dump(mode="json"))
            shapes.append(entry)
    return sha256(
        json.dumps(shapes, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def friction_drag(
    surfaces: list[DragSurface],
    reference_area_m2: float,
    mach: float,
    reynolds_diameter: float,
) -> float:
    """Compressible turbulent wall shear on body and fin wetted areas (NACA-793 / Barrowman)."""
    diameter = 2 * sqrt(reference_area_m2 / pi)
    total = 0.0
    for surface in surfaces:
        local_re = reynolds_diameter * surface.length_m / diameter
        cf = _compressible_friction(
            local_re, surface.length_m, surface.roughness_m, mach
        )
        total += cf * surface.wetted_area_m2 * surface.form_factor / reference_area_m2
    return total


def finished_table(design: RocketDesign) -> Su2Drag:
    """The solved table with the roughness entered in the design. CFD gives only the
    pressure; friction is added from these surfaces during the flight."""
    table, rough = design.su2_drag, {}
    for c in design.components:
        finish = getattr(c, "surface_finish", None)
        if finish is not None and finish.roughness_type == "equivalent_sand_grain":
            rough[c.id] = finish.roughness_m
    surfaces = [
        s.model_copy(update={"roughness_m": rough.get(s.component_id, s.roughness_m)})
        for s in table.surfaces
    ]
    for surface in surfaces:
        if surface.roughness_m >= surface.length_m / 100:
            raise ValueError(
                f"{surface.component_id}: 표면 거칠기(ks)는 길이의 1/100보다 작아야 합니다."
            )
    return table.model_copy(update={"surfaces": surfaces})


@dataclass(frozen=True)
class Su2Function:
    table: Su2Drag
    correct_incidence: bool = True

    def __call__(self, alpha, beta, mach, reynolds, pitch_rate, yaw_rate, roll_rate):
        cd0 = self._cd0(mach, reynolds)
        return cd0 * axial_drag_factor(alpha, beta) if self.correct_incidence else cd0

    def _cd0(self, mach: float, reynolds: float) -> float:
        if not isfinite(mach) or mach < 0:
            raise ValueError("Invalid Mach number.")
        if not isfinite(reynolds) or reynolds < 0:
            raise ValueError("Invalid Reynolds number.")
        rows = self.table.samples
        if mach > rows[-1].mach:
            raise ValueError(
                f"Mach {mach:g} exceeds the SU2 drag table limit {rows[-1].mach:g}."
            )
        i = bisect_left(rows, mach, key=lambda s: s.mach)
        if self.table.surfaces:
            if i == 0:
                pressure = rows[0].cd_pressure
            else:
                a, b = rows[i - 1 : i + 1]
                frac = (mach - a.mach) / (b.mach - a.mach)
                pressure = a.cd_pressure + (b.cd_pressure - a.cd_pressure) * frac
            return pressure + friction_drag(
                self.table.surfaces, self.table.reference_area_m2, mach, reynolds
            )
        if i == 0:
            return rows[0].cd
        a, b = rows[i - 1 : i + 1]
        return a.cd + (b.cd - a.cd) * (mach - a.mach) / (b.mach - a.mach)


def su2_report(design: RocketDesign) -> DragReport:
    table = design.su2_drag
    if (
        not design.step_airframe
        or table.step_sha256 != design.step_airframe.sha256
        or table.geometry_sha256 != geometry_hash(design)
    ):
        raise ValueError(
            "STEP 형상이 변경되었습니다. 기존 SU2 항력을 해제하거나 새로 해석하세요."
        )
    section_label = {
        "square": "square-edged plate",
        "double_wedge": "symmetric double-wedge",
        "hexagonal": "symmetric hexagonal-bevel",
    }[table.fin_section]
    layered = table.body_layers != "off"
    finished = finished_table(design)
    if finished != table:
        # Show the friction that the flight uses, at the solved Reynolds numbers.
        rows = []
        for s in table.samples:
            friction = friction_drag(
                finished.surfaces,
                table.reference_area_m2,
                s.mach,
                s.reynolds_diameter,
            )
            rows.append(
                s.model_copy(
                    update={"skin_friction": friction, "cd": s.cd_pressure + friction}
                )
            )
        table = finished.model_copy(update={"samples": rows})
    warnings = []
    if table.samples[0].mach < 1:
        warnings.append(
            "SU2 can overestimate subsonic drag even without a boattail. At Mach 0.9, "
            "the original 3D fine-mesh total Cd was 32–59% above measurements for the two square-base "
            "bodies in NACA RM L53I01. For flights up to Mach 1.2, prefer transonic_v1 "
            "when it supports the airframe."
        )
    if layered:
        warnings.append(
            "The axisymmetric body and base pressures omit fin effects on the wake. "
            "Check mesh sensitivity. Local base pressure tests do not validate the entire base force."
        )
    elif any(
        isinstance(c, SurfaceDesign) and c.surface.surface_type == "tail"
        for c in design.components
    ):
        warnings.append(
            "Diameter changes are meshed without wall-layer refinement. Against free-flight "
            "tests the drag saved by a boattail is overestimated, most strongly near and "
            "above Mach 1. Use the result for comparison, not as a final Cd."
        )
    method = (
        f"SU2 axisymmetric RANS-{table.body_layers} body and base pressure with "
        f"3D RANS-SA {section_label} fin pressure"
        if layered
        else f"SU2 3D RANS-SA pressure drag ({section_label} fins)"
    )
    return DragReport(
        model=table.model,
        reference_area_m2=table.reference_area_m2,
        reference_temperature_k=TEMPERATURE,
        reference_pressure_pa=PRESSURE,
        max_mach=table.samples[-1].mach,
        samples=[
            DragSample(
                mach=s.mach,
                reynolds_diameter=s.reynolds_diameter,
                skin_friction=s.skin_friction,
                total_off=s.cd,
                total_on=s.cd,
            )
            for s in table.samples
        ],
        notes=[
            f"{method} at zero incidence with a closed base "
            "combined with NACA-793 / Barrowman compressible turbulent skin friction."
            if table.surfaces
            else "SU2 3D RANS-SA, zero incidence, closed base. Both thrust phases use the same whole-vehicle Cd.",
            "Flight callbacks adjust turbulent skin friction for local atmospheric Reynolds number. "
            "Both thrust phases share the closed-base pressure Cd (no exhaust plume model)."
            if table.surfaces
            else "Fixed reference atmosphere. No jet, boundary layer refinement or independent validation. Check mesh sensitivity.",
            *warnings,
            incidence_note(design.incidence_model),
            "The first pressure Cd is held below the first Mach. Exceeding the final Mach stops the flight.",
        ],
    )
