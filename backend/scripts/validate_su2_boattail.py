"""Compare SU2 boattail drag changes with NACA RM L53I01 (Stoney, 1953).

Run from backend/ with Gmsh (SU2 is downloaded when absent):
    python scripts/validate_su2_boattail.py --output ../docs/validation/su2_boattail_audit.json

The free-flight models share one nose and one set of three fins and differ only in
the afterbody, so the measured difference from the square-base model isolates the
boattail. Their fins sit on the boattail, which the UARC editor does not accept; the
geometry is therefore passed straight to the UARC mesher and solver settings.
Measured Cd is read from Figs. 3 and 4 (about ±0.005; stated test scatter ±0.008).
"""

import argparse
import json
import math
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.schemas import Su2Options
from app.schemas.aerodynamics import DragSurface
from app.su2 import Su2Job, executable
from app.su2_install import install

INCH = 0.0254
RADIUS, NOSE = 0.75 * INCH, 7.13 * 1.5 * INCH
CHORD, SPAN, THICKNESS = 1.8 * INCH, 1.80 * INCH, 0.05 * INCH
MACH = [0.9, 1.05, 1.2]
# afterbody length/diameter -> base/maximum radius -> measured total Cd at MACH
MEASURED = {
    1.78: {
        1.0: [0.250, 0.361, 0.339],
        0.7: [0.167, 0.260, 0.255],
        0.438: [0.137, 0.281, 0.279],
    },
    5.0: {
        1.0: [0.277, 0.380, 0.361],
        0.7: [0.205, 0.271, 0.268],
        0.438: [0.155, 0.227, 0.225],
    },
}


def model(fineness: float, ratio: float):
    length = NOSE + fineness * 2 * RADIUS
    # All fin trailing edges meet the centerline at 87% of the body length.
    trailing = 0.87 * length + RADIUS
    tip = RADIUS + SPAN
    nose = [[NOSE * i / 24, RADIUS * (2 * i / 24 - (i / 24) ** 2)] for i in range(25)]
    body = [[NOSE, RADIUS], [length, RADIUS * ratio]]
    shape = {
        "length": length,
        "radius": RADIUS,
        "count": 3,
        "nose": nose,
        "body": body,
        "fin": [
            [trailing - CHORD, RADIUS],
            [trailing - CHORD + SPAN, tip],
            [trailing + SPAN, tip],
            [trailing, RADIUS],
        ],
        "fin_radius": RADIUS,
        "span_radius": tip,
        "thickness": THICKNESS,
        "fin_section": "hexagonal",
    }
    outline = [*nose, body[1]]
    wetted = sum(
        math.pi * (r0 + r1) * math.hypot(x1 - x0, r1 - r0)
        for (x0, r0), (x1, r1) in zip(outline, outline[1:], strict=False)
    )
    common = {"form_factor": 1.0}
    surfaces = [
        DragSurface(
            component_id="body",
            kind="body",
            length_m=length,
            wetted_area_m2=wetted,
            **common,
        ),
        DragSurface(
            component_id="fins",
            kind="fin",
            length_m=CHORD,
            wetted_area_m2=6 * CHORD * SPAN,
            **common,
        ),
    ]
    return shape, surfaces


def solve(folder: Path, fineness: float, ratio: float, level: str) -> dict:
    shape, surfaces = model(fineness, ratio)
    options = Su2Options(mach=MACH, level=level, iterations=2500)
    job = Su2Job(folder)
    info, _ = job.mesh(shape, options)
    solver = executable() or str(install())
    samples, _ = job.sweep(solver, shape, surfaces, options)
    print(
        f"{fineness} {ratio} {level}: {[round(s.cd, 4) for s in samples]}", flush=True
    )
    return {
        "level": level,
        "cells": info["cells"],
        "cd": [round(s.cd, 4) for s in samples],
        "cd_pressure": [round(s.cd_pressure, 4) for s in samples],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--levels", nargs="+", default=["standard", "fine"])
    args = parser.parse_args()
    cases = [
        (fineness, ratio, level)
        for level in args.levels
        for fineness, ratios in MEASURED.items()
        for ratio in ratios
    ]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        runs = list(
            pool.map(lambda c: solve(Path(tmp) / "-".join(map(str, c)), *c), cases)
        )
    solved = dict(zip(cases, runs, strict=True))
    rows = []
    for (fineness, ratio, level), run in solved.items():
        square = solved[fineness, 1.0, level]
        measured = MEASURED[fineness]
        rows.append(
            {
                "afterbody_length_over_diameter": fineness,
                "base_radius_ratio": ratio,
                "half_angle_deg": round(
                    math.degrees(math.atan((1 - ratio) / (2 * fineness))), 2
                ),
                "mach": MACH,
                **run,
                "measured_cd": measured[ratio],
                "delta_cd": [
                    round(a - b, 4)
                    for a, b in zip(run["cd"], square["cd"], strict=True)
                ],
                "measured_delta_cd": [
                    round(a - b, 4)
                    for a, b in zip(measured[ratio], measured[1.0], strict=True)
                ],
            }
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "NACA RM L53I01 (Stoney, 1953), Figs. 1, 3 and 4",
        "reading_uncertainty_cd": 0.005,
        "test_scatter_cd": 0.008,
        "rows": rows,
    }
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
