"""Compare the subsonic drag models with published flights. No constant is fitted.

Run from backend/: uv run python scripts/validate_subsonic_drag.py \
    --output ../docs/validation/subsonic_drag_audit.json
Sources, assumptions and conclusions: docs/AERODYNAMICS.md, subsonic_v2.
"""

import argparse
import json
from itertools import pairwise
from math import acos, atan, cos, hypot, pi, radians, sin, sqrt
from pathlib import Path

from app.aerodynamics import (
    ATTACHED_BOATTAIL_RAD,
    FIN_EDGE_CD,
    GUIDE_CD,
    drag_coefficients,
)
from app.design import compile_design
from app.schemas import RocketDesign
from app.schemas.aerodynamics import (
    DETAILED_MODELS,
    DragGeometry,
    DragSurface,
    TransonicGeometry,
)
from app.transonic_drag import boattail_wave_cd, fin_wave_cd, nose_wave_cd

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "design.json"
INCH, FOOT = 0.0254, 0.3048
MODELS = ("subsonic_v1", "subsonic_v2")


def geometry(
    model, radius, sections, fins, ks=0.0, section="airfoil", guide=0.0, sweep=None
):
    """Tangent-ogive, von Karman or parabolic nose, then (length, aft radius) sections.

    The app refuses some of these shapes, such as a tube behind a boattail, so this is
    not compile_drag. It separates the flow behind a steep boattail as compile_drag does.
    """
    (nose, kind), *rest = sections
    if kind == "ogive":
        arc = (radius**2 + nose**2) / (2 * radius)
        line = [
            (nose * i / 400, sqrt(arc**2 - (nose * (1 - i / 400)) ** 2) + radius - arc)
            for i in range(401)
        ]
    elif kind == "vonkarman":
        angles = [acos(1 - i / 200) for i in range(401)]
        line = [
            (nose * i / 400, radius * sqrt(max(0, a - sin(2 * a) / 2) / pi))
            for i, a in enumerate(angles)
        ]
    else:
        line = [
            (nose * i / 400, radius * (i / 200 - (i / 400) ** 2)) for i in range(401)
        ]
    profile = list(line)
    for length, aft in rest:
        line.append((line[-1][0] + length, aft))
    total = line[-1][0]
    wetted = sum(
        pi * (r0 + r1) * hypot(x1 - x0, r1 - r0)
        for (x0, r0), (x1, r1) in pairwise(line)
    )
    count, root, tip, span, thickness, mount = fins
    planform = (root + tip) * span / 2
    chord = 2 / 3 * (root**2 + root * tip + tip**2) / (root + tip)
    area = pi * radius**2
    fineness = total / (2 * radius)
    detailed = model in DETAILED_MODELS
    waves = None
    if model == "transonic_v1":
        waves = TransonicGeometry(
            nose_wave_cd=nose_wave_cd(kind, profile, nose, radius, radius),
            fin_wave_cd=fin_wave_cd(
                count,
                root,
                tip,
                span,
                thickness,
                root - tip if sweep is None else sweep,
                radius,
            ),
            boattail_wave_cd=sum(
                boattail_wave_cd(atan((r0 - r1) / (x1 - x0)), r0, r1, radius)
                for (x0, r0), (x1, r1) in pairwise(line[400:])
                if r1 < r0 and atan((r0 - r1) / (x1 - x0)) <= ATTACHED_BOATTAIL_RAD
            ),
        )
    base_square = line[-1][1] ** 2 + sum(
        r0**2 - r1**2
        for (x0, r0), (x1, r1) in pairwise(line[400:])
        if atan((r0 - r1) / (x1 - x0)) > ATTACHED_BOATTAIL_RAD
    )
    terms = {
        "edge_cd": FIN_EDGE_CD.get(section, 0.0) * count * thickness * span / area,
        "covered_ratio": root * mount / planform,
    }
    return DragGeometry(
        model=model,
        reference_radius_m=radius,
        body_length_m=total,
        base_radius_m=min(sqrt(base_square), radius),
        launch_guide_cd=guide / area if detailed else 0.0,
        transonic=waves,
        surfaces=[
            DragSurface(
                component_id="body",
                kind="body",
                length_m=total,
                wetted_area_m2=wetted,
                form_factor=1
                + 60 / fineness**3
                + 0.0025 * (total - nose) / (2 * radius),
                roughness_m=ks,
            ),
            DragSurface(
                component_id="fins",
                kind="fin",
                length_m=chord,
                wetted_area_m2=2 * count * planform,
                form_factor=1 + 2 * thickness / chord,
                roughness_m=ks,
                **(terms if detailed else {}),
            ),
        ],
    )


def alpha_flights():
    """Estes TR-11, pp. 42-46: Cd back-calculated from tracked altitudes, 3 fins."""
    radius, lug = 0.976 / 2 * INCH, GUIDE_CD["launch_lug"] * pi * (0.17 * INCH) ** 2 / 4
    short = [(2.75, "ogive"), (7.75, None)]
    alpha = (2.25, 1.5, 1.6, 0.093)
    rows = []
    for name, section, sections, fin, speed, measured in (
        ("Type A", "square", short, alpha, 82, 0.975),
        ("Type B", "rounded", short, alpha, 97, 0.781),
        ("Type C", "airfoil", short, alpha, 101, 0.650),
        (
            "Up-Rated",
            "airfoil",
            [(2.75, "ogive"), (7.75, None), (1.5, 0.368)],
            (1.5, 0.6, 2.0, 0.0625),
            112,
            0.421,
        ),
    ):
        scaled = [(sections[0][0] * INCH, "ogive")] + [
            (length * INCH, radius if aft is None else aft * INCH)
            for length, aft in sections[1:]
        ]
        for ks in (0.0, 20e-6, 60e-6):
            row = {"model_rocket": name, "ks_um": ks * 1e6, "measured_cd": measured}
            for model in MODELS:
                shape = geometry(
                    model,
                    radius,
                    scaled,
                    (3, *(value * INCH for value in fin), radius),
                    ks,
                    section,
                    lug,
                )
                reynolds = speed * FOOT * 2 * radius / 1.53e-5
                value = drag_coefficients(shape, speed * FOOT / 343, reynolds).total_off
                row[model] = round(value, 3)
                row[f"{model}_error_percent"] = round((value / measured - 1) * 100, 1)
            rows.append(row)
    return rows


def boattail_flights():
    """NACA RM L53I01 at Mach 0.8-0.9 against the Mach 0.7 limit; sharp thin fins."""
    radius, chord = 0.01905, 0.04572
    rows = []
    for aft, ratio, measured in (
        (1.78, 1.0, 0.250),
        (1.78, 0.7, 0.167),
        (1.78, 0.438, 0.137),
        (5.0, 1.0, 0.277),
        (5.0, 0.7, 0.205),
        (5.0, 0.438, 0.155),
    ):
        row = {"afterbody_l_d": aft, "base_ratio": ratio, "measured_cd": measured}
        for model in MODELS:
            shape = geometry(
                model,
                radius,
                [(7.13 * 2 * radius, "parabolic"), (aft * 2 * radius, radius * ratio)],
                (3, chord, chord, chord, 0.00127, radius),
            )
            reynolds = 1.225 * 0.7 * 340.3 * 2 * radius / 1.789e-5
            row[model] = round(drag_coefficients(shape, 0.7, reynolds).total_off, 3)
        rows.append(row)
    return rows


def transonic_bodies():
    """transonic_v1 against the total Cd of six NACA RM L53I01 bodies."""
    radius, chord = 0.01905, 0.04572
    rows = []
    for aft, ratio, measured in (
        (1.78, 1.0, (0.250, 0.361, 0.339)),
        (1.78, 0.7, (0.167, 0.260, 0.255)),
        (1.78, 0.438, (0.137, 0.281, 0.279)),
        (5.0, 1.0, (0.277, 0.380, 0.361)),
        (5.0, 0.7, (0.205, 0.271, 0.268)),
        (5.0, 0.438, (0.155, 0.227, 0.225)),
    ):
        shape = geometry(
            "transonic_v1",
            radius,
            [(7.13 * 2 * radius, "parabolic"), (aft * 2 * radius, radius * ratio)],
            (3, chord, chord, chord, 0.00127, radius),
            sweep=chord,
        )
        for mach, value in zip((0.9, 1.05, 1.2), measured, strict=True):
            reynolds = 1.225 * mach * 340.3 * 2 * radius / 1.789e-5
            cd = drag_coefficients(shape, mach, reynolds)
            rows.append(
                {
                    "afterbody_l_d": aft,
                    "base_ratio": ratio,
                    "mach": mach,
                    "measured_cd": value,
                    "transonic_v1": round(cd.total_off, 3),
                    "of_which_base": round(cd.base_off, 3),
                    "error_percent": round((cd.total_off / value - 1) * 100, 1),
                }
            )
    return rows


def near_sonic():
    """compressible_v1 against the two square-base NACA bodies.

    The model accepts neither the parabolic nose nor the 45 degree fins, so a cone
    of the same fineness and unswept fins of the same area stand in for them.
    """
    radius, nose = 0.01905, 7.13 * 2 * 0.01905
    rows = []
    for aft, measured in ((1.78, (0.250, 0.361, 0.339)), (5.0, (0.277, 0.380, 0.361))):
        payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        body, cone, fins = payload["components"][:3]
        length = aft * 2 * radius
        body.update(length=length, outer_radius=radius)
        cone["surface"].pop("haack_c")
        cone["surface"].update(
            kind="conical",
            length=nose,
            position=length + nose,
            base_radius=radius,
            rocket_radius=radius,
        )
        fins["thickness"] = 0.00127
        fins["surface"].update(
            n=3,
            root_chord=0.04572,
            tip_chord=0.04572,
            span=0.04572,
            sweep_length=0,
            rocket_radius=radius,
            position=0.046,
        )
        payload.update(
            motor=None,
            rail_buttons=None,
            components=[body, cone, fins],
            automatic_drag={"model": "compressible_v1"},
        )
        config, _ = compile_design(RocketDesign.model_validate(payload))
        for mach, value in zip((0.9, 1.05, 1.2), measured, strict=True):
            cd = drag_coefficients(
                config.rocket.automatic_drag,
                mach,
                1.225 * mach * 340.3 * 2 * radius / 1.789e-5,
            )
            rows.append(
                {
                    "afterbody_l_d": aft,
                    "mach": mach,
                    "measured_cd": value,
                    "compressible_v1": round(cd.total_off, 3),
                    "of_which_base": round(cd.base_off, 3),
                    "error_percent": round((cd.total_off / value - 1) * 100, 1),
                }
            )
    return rows


L1395 = (
    "0 0 .02 100 .04 1400 .1 1800 .2 1500 .4 1540 .8 1591 1.1 1641 2.4 1481 2.8 1446 "
    "3 1500 3.18 830 3.35 100 3.45 0"
)
K828 = (
    "0 0 .01 1112.06 .02 1238.6 .04 1303.79 .06 1135.06 .08 1077.54 .13 1031.53 "
    ".2 1016.19 .5 993.18 .65 1004.68 1 985.51 1.08 974.01 1.19 974.01 1.42 954.83 "
    "1.51 935.66 1.69 912.65 1.75 885.81 1.83 893.48 1.89 843.63 1.95 774.6 2 667.23 "
    "2.15 444.82 2.2 364.29 2.23 260.76 2.27 184.06 2.33 111.21 2.39 49.85 2.5 0"
)


def apogee(cd, flight):
    """Windless point mass that turns with its velocity after the rail."""
    numbers = [float(value) for value in flight["thrust"].split()]
    curve = list(zip(numbers[::2], numbers[1::2], strict=True))
    total = sum((f0 + f1) / 2 * (t1 - t0) for (t0, f0), (t1, f1) in pairwise(curve))
    area = pi * flight["radius"] ** 2
    heading = (cos(radians(flight["inclination"])), sin(radians(flight["inclination"])))
    x = z = vx = vz = time = impulse = 0.0
    step = 0.002
    while time < 1 or vz > 0:
        thrust = next(
            (
                f0 + (f1 - f0) * (time - t0) / (t1 - t0)
                for (t0, f0), (t1, f1) in pairwise(curve)
                if t0 <= time < t1
            ),
            0.0,
        )
        impulse += thrust * step
        mass = flight["mass"] - flight["propellant"] * min(1, impulse / total)
        kelvin = flight["temperature"] - 0.0065 * z
        density = (
            flight["pressure"]
            * (kelvin / flight["temperature"]) ** 5.2559
            / (287.05 * kelvin)
        )
        viscosity = 1.458e-6 * kelvin**1.5 / (kelvin + 110.4)
        speed = hypot(vx, vz)
        reynolds = density * speed * 2 * flight["radius"] / viscosity
        drag = cd(speed / sqrt(1.4 * 287.05 * kelvin), reynolds, thrust > 0)
        force = (thrust - density * speed**2 / 2 * area * drag) / mass
        on_rail = hypot(x, z) <= flight["rail"]
        if on_rail:
            along = max(0.0, force - 9.81 * heading[1])
            ax, az = along * heading[0], along * heading[1]
        else:
            heading = (vx / speed, vz / speed)
            ax, az = force * heading[0], force * heading[1] - 9.81
        vx, vz = vx + ax * step, vz + az * step
        x, z, time = x + vx * step, z + vz * step, time + step
    return z


def team_flights():
    """Barometric apogees and inputs published with RocketPy's flight examples.

    The Notre Dame design review gives the 134 in length, 23 in upper tube and
    1/8 in fins with sanded edges. Bella Lui's fin thickness and both teams' button
    size and finish are not published, so every combination below is reported.
    """
    buttons = 2 * GUIDE_CD["rail_button"] * 0.018 * 0.012
    ndrt = {
        "radius": 0.1015,
        "mass": 18.998 + 1.848 + 2.475,
        "propellant": 2.475,
        "thrust": L1395,
        "temperature": 278.0,
        "pressure": 99500.0,
        "rail": 3.353,
        "inclination": 90,
    }
    ndrt_body = [
        (0.610, "ogive"),
        (0.584, 0.1015),
        (0.127, 0.0775),
        (134 * INCH - 1.321, 0.0775),
    ]
    bella = {
        "radius": 0.078,
        "mass": 19.051,
        "propellant": 0.824,
        "thrust": K828,
        "temperature": 286.6,
        "pressure": 98043.0,
        "rail": 4.2,
        "inclination": 89,
    }
    bella_body = [(0.242, "ogive"), (2.3856, 0.078), (0.05, 0.0675)]
    ndrt_fin = (4, 0.152, 0.0762, 0.165, 0.125 * INCH, 0.0775)
    cases = [
        ("NDRT 2020", 1316.7, ndrt, ndrt_body, ndrt_fin, section, ks)
        for section in ("square", "rounded")
        for ks in (0.0, 20e-6, 60e-6)
    ] + [
        (
            "Bella Lui",
            458.97,
            bella,
            bella_body,
            (3, 0.28, 0.125, 0.2, thickness, 0.078),
            section,
            20e-6,
        )
        for section in ("square", "rounded", "airfoil")
        for thickness in (0.003, 0.005)
    ]
    rows = []
    for name, measured, flight, body, fin, section, ks in cases:
        row = {
            "rocket": name,
            "measured_apogee_m": measured,
            "fin_section": section,
            "fin_thickness_mm": round(fin[4] * 1000, 2),
            "ks_um": ks * 1e6,
        }
        for model in MODELS:
            shape = geometry(model, flight["radius"], body, fin, ks, section, buttons)

            def cd(mach, reynolds, powered, shape=shape):
                values = drag_coefficients(shape, mach, reynolds)
                return values.total_on if powered else values.total_off

            height = apogee(cd, flight)
            row[f"{model}_m"] = round(height, 1)
            row[f"{model}_error_percent"] = round((height / measured - 1) * 100, 1)
        rows.append(row)
    # Integrator check: RocketPy reports 460.5 m and 1293.4 m for these constants.
    check = {
        "Bella Lui, Cd 0.43": round(apogee(lambda *_: 0.43, bella), 1),
        "NDRT 2020, Cd 0.44": round(apogee(lambda *_: 0.44, ndrt), 1),
    }
    return rows, check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    teams, check = team_flights()
    report = {
        "alpha_flights": alpha_flights(),
        "naca_rm_l53i01": boattail_flights(),
        "transonic_v1_naca_rm_l53i01": transonic_bodies(),
        "compressible_v1_near_sonic": near_sonic(),
        "team_flights": teams,
        "integrator_check_m": check,
    }
    text = json.dumps(report, indent=2, ensure_ascii=False)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
