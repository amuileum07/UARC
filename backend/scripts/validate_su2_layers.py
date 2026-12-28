"""Reproduce the NACA wall-layer audit with SU2 8.6.0 and Gmsh 5.0.0.

Run from backend/ with python -m scripts.validate_su2_layers --work-dir NEW_DIR
--output ../docs/validation/su2_layers_audit.json. Use --collect to re-read
the same directory. Never mix the point pressure taps and total force data.
"""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import mean

import numpy as np
from pydantic import ValidationError

from app.schemas import Su2Options
from app.su2 import (
    Su2Job,
    case_config,
    combine_body_pressure,
    executable,
    read_breakdown,
    read_history,
)
from app.su2_body import read_body_surface, surface_fields, write_body_mesh
from app.su2_drag import PRESSURE, friction_drag
from scripts.validate_su2_boattail import INCH, MACH, MEASURED, model

TAP_MACH = [0.91, 1.05, 1.14]
# Approximate edge-port readings of (p_b - p_inf)/q_inf, NACA TN 3372.
# Fig. 11, A (mean of two tests), Fig. 10, D (squares). No area averaging.
EDGE_CP = {"A": [-0.118, -0.222, -0.210], "D": [0.046, -0.020, -0.045]}
MODELS = ("SA", "SST")


def peck_model(label):
    """Approximate Fig. 1 with flat fins and a closed base, including D."""
    radius = 2.5 * INCH
    front = 17.5 * INCH
    arc_radius = (front**2 + radius**2) / (2 * radius)
    nose = [
        [x, math.sqrt(arc_radius**2 - (front - x) ** 2) - arc_radius + radius]
        for x in [front * i / 32 for i in range(33)]
    ]
    nose[0][1] = 0.0
    trailing = (55.5 - 0.7) * INCH
    length = (55.5 if label == "A" else 61.7) * INCH
    body = [[front, radius]]
    if label == "D":
        body.extend([[trailing, radius], [length, 1.65 * INCH]])
    else:
        body.append([length, radius])
    tip = 6.7 * INCH
    return {
        "length": length,
        "radius": radius,
        "count": 4,
        "nose": nose,
        "body": body,
        "fin": [
            [trailing - 8.4 * INCH, radius],
            [trailing - 1.3 * INCH, tip],
            [trailing, tip],
            [trailing, radius],
        ],
        "fin_radius": radius,
        "span_radius": tip,
        "thickness": 0.09 * INCH,
        "fin_section": "square",
    }


def tap_cp(path, shape, mach):
    # At a stationary no-slip wall, SU2's dimensional total energy per
    # volume is p/(gamma-1). Sample midway between adjacent fins.
    a = np.genfromtxt(path, delimiter=",", names=True)
    on_base = np.isclose(a["x"], shape["length"], atol=1e-8, rtol=0)
    if "z" in a.dtype.names:
        on_base &= np.isclose(a["y"], a["z"], atol=1e-8, rtol=0)
        r = np.hypot(a["y"], a["z"])[on_base]
    else:
        r = a["y"][on_base]
    r_tap = shape["body"][-1][1] - 0.38 * INCH
    if not np.min(r) < r_tap < np.max(r):
        raise ValueError("tap outside base")
    for name in a.dtype.names:
        if name.startswith("Momentum_") and not np.allclose(a[name][on_base], 0):
            raise ValueError("Expected a stationary no-slip base")
    cp = (0.4 * a["Energy"][on_base] / PRESSURE - 1) / (0.7 * mach**2)
    if not np.isfinite(cp).all():
        raise ValueError("non-finite edge pressure")
    order = np.argsort(r)
    value = float(np.interp(r_tap, r[order], cp[order]))
    if "z" not in a.dtype.names:
        xyz, pressure, _ = surface_fields(path.with_suffix(".vtk"))
        disk = np.flatnonzero(np.isclose(xyz[:, 0], shape["length"], rtol=1e-6, atol=0))
        disk = disk[np.argsort(xyz[disk, 1])]
        direct = np.interp(r_tap, xyz[disk, 1], pressure[disk])
        if not math.isclose(value, direct, abs_tol=1e-5):
            raise ValueError(f"Pressure mismatch in {path}")
    return value


def run_case(directory, shape, mach, turbulence, surfaces, collect, *, limit=4500):
    """Use one thread per solver and the production residual and Cd gates."""
    attempts = ["", "-retry"]
    if directory.name == "control":
        # The very small raw Cd of the coarse comparison case may require
        # a stricter stopping tolerance to pass the relative range check.
        attempts.append("-strict")
    for suffix in attempts:
        folder = directory / f"{mach}-{turbulence or '3d'}{suffix}"
        retry = suffix == "-retry"
        reynolds, cfg = case_config(
            shape,
            mach,
            5500 if retry and turbulence is None and surfaces is None else limit,
            cautious=retry,
            split_walls=turbulence is None,
            axis_model=turbulence,
        )
        if suffix == "-strict":
            cfg = cfg.replace("CONV_CAUCHY_EPS= 3E-5", "CONV_CAUCHY_EPS= 1E-6")
        log = folder / "solver.log"
        if not collect:
            folder.mkdir()
            (folder / "run.cfg").write_text(cfg, encoding="ascii")
            Su2Job(folder)._run([executable(), "-t", "1", "run.cfg"], log, 1200)
        elif (folder / "run.cfg").read_text(encoding="ascii") != cfg:
            raise ValueError(f"Configuration mismatch in {folder}")
        text = log.read_text(encoding="utf-8", errors="replace")
        if "Release 8.6.0" not in text or "Exit Success" not in text:
            raise ValueError(f"Missing SU2 8.6.0 completion in {folder}")
        if "All convergence criteria satisfied" not in text:
            continue
        extra = {}
        if turbulence is None and surfaces:
            area = math.pi * shape["radius"] ** 2
            extra = dict(
                breakdown_path=folder / "forces_breakdown.dat",
                skin_friction=friction_drag(surfaces, area, mach, reynolds),
            )
        try:
            sample = read_history(
                folder / "history.csv", mach, reynolds, axis_model=turbulence, **extra
            )
        except ValidationError:
            continue
        if not extra:
            pressure, viscous = read_breakdown(folder / "forces_breakdown.dat")
            if abs(pressure + viscous - sample.cd) > sample.cd_range + 5e-6:
                raise ValueError(f"Force/history mismatch in {folder}")
        return folder, sample
    return None, None


def mesh_info(folder):
    path = folder / "flow.su2"
    with path.open(encoding="ascii") as file:
        cells = int(
            next(line for line in file if line.startswith("NELEM")).split("=")[1]
        )
    return dict(cells=cells, sha256=sha256(path.read_bytes()).hexdigest())


def prepare(root, shape, level, machs, control, collect):
    options = Su2Options(level=level, mach=machs, body_layers="SST", iterations=4500)
    if not collect:
        Su2Job(root).mesh(shape, options)
        if control:
            (root / "control").mkdir()
            write_body_mesh(
                root / "control" / "flow.su2", shape, options, coarse_control=True
            )
    if json.loads((root / "mesh.json").read_text())["gmsh"] != "5.0.0":
        raise ValueError("Use Gmsh 5.0.0")
    if json.loads((root / "geometry.json").read_text())["shape"] != shape:
        raise ValueError(f"Geometry mismatch in {root}")
    meshes = {"sector": mesh_info(root), "layers": mesh_info(root / "body")}
    if control:
        meshes["control"] = mesh_info(root / "control")
    return meshes


def record(folder, sample):
    return dict(
        iterations=sample.iterations,
        retry=folder.name.endswith(("-retry", "-strict")),
        log_rms_density=sample.log_rms_density,
        residual_drop=sample.residual_drop,
        cd_range=sample.cd_range,
    )


def vehicle(args, level, ld, ratio):
    shape, surfaces = model(ld, ratio)
    root = args.work_dir / level / f"{ld}-{ratio}"
    control = level == "preview"
    meshes = prepare(root, shape, level, MACH, control, args.collect)
    rows = []
    for mach, ref in zip(MACH, MEASURED[ld][ratio], strict=True):
        if not control and mach != 0.9:
            continue
        sector, baseline = run_case(
            root,
            shape,
            mach,
            None,
            surfaces,
            args.collect,
            limit=2500 if control else 4500,
        )
        if baseline is None:
            raise ValueError(f"Unconverged sector at {root} M={mach}")
        cd = {"3d": baseline.cd}
        base = {"3d": read_breakdown(sector / "forces_breakdown.dat", "base")[0]}
        diagnostics = {"3d": record(sector, baseline)}
        for method in MODELS:
            path, body = run_case(
                root / "body", shape, mach, method, None, args.collect
            )
            if body is None:
                raise ValueError(f"Unconverged {root} {method} M={mach}")
            combined = combine_body_pressure(shape, baseline, sector, body, path)
            result = combined.body_solution
            cd[method] = combined.cd
            base[method] = result.base_cd
            diagnostics[method] = dict(
                **record(path, body), max_y_plus=result.max_y_plus
            )
            if control:
                # Deliberately unresolved. Never submit this diagnostic to a flight.
                coarse, raw = run_case(
                    root / "control", shape, mach, method, None, args.collect
                )
                if raw is None:
                    raise ValueError(f"Unconverged control at {root} {method} M={mach}")
                pressure, _ = read_breakdown(coarse / "forces_breakdown.dat")
                name = f"coarse_{method}"
                cd[name] = pressure + result.fin_pressure_cd + baseline.skin_friction
                y = surface_fields(coarse / "surface.vtk")[2]
                diagnostics[name] = dict(
                    **record(coarse, raw), max_y_plus=float(max(y))
                )
        rows.append(
            dict(
                mach=mach,
                measured_cd=ref,
                cd=cd,
                base_cd=base,
                fin_pressure_cd=result.fin_pressure_cd,
                skin_friction=baseline.skin_friction,
                diagnostics=diagnostics,
            )
        )
    return dict(level=level, ld=ld, radius_ratio=ratio, meshes=meshes, rows=rows)


def taps(args, label):
    root = args.work_dir / "taps" / label
    shape = peck_model(label)
    meshes = prepare(root, shape, "preview", TAP_MACH, True, args.collect)
    rows = []
    for mach, ref in zip(TAP_MACH, EDGE_CP[label], strict=True):
        cp, base, diagnostics = {}, {}, {}
        for turb in (None, *MODELS):
            folder, history = run_case(
                root / "body" if turb else root, shape, mach, turb, None, args.collect
            )
            key = turb or "3d"
            if history is None:
                cp[key] = None
                diagnostics[key] = {"unconverged": True}
                continue
            diagnostics[key] = record(folder, history)
            if turb:
                pressure = read_breakdown(folder / "forces_breakdown.dat")[0]
                base[key], y = read_body_surface(
                    folder / "surface.vtk", shape, pressure
                )
                diagnostics[key]["max_y_plus"] = y
            else:
                base[key] = read_breakdown(folder / "forces_breakdown.dat", "base")[0]
            cp[key] = tap_cp(folder / "surface.csv", shape, mach)
        for model_name in MODELS:
            folder, history = run_case(
                root / "control", shape, mach, model_name, None, args.collect
            )
            if history is None:
                raise ValueError(
                    f"Unconverged tap control at {root} {model_name} M={mach}"
                )
            key = f"coarse_{model_name}"
            cp[key] = tap_cp(folder / "surface.csv", shape, mach)
            diagnostics[key] = dict(
                **record(folder, history),
                max_y_plus=float(max(surface_fields(folder / "surface.vtk")[2])),
            )
        rows.append(
            dict(
                mach=mach, measured_cp=ref, cp=cp, base_cd=base, diagnostics=diagnostics
            )
        )
    return dict(configuration=label, meshes=meshes, rows=rows)


def metrics(rows, field):
    matched = [r for r in rows if None not in r[field].values()]
    if not matched:
        raise ValueError("No matched comparisons")
    ref = [r[f"measured_{field}"] for r in matched]
    stats = {"matched": len(ref), "requested": len(rows)}
    for name in matched[0][field]:
        errors = [abs(r[field][name] - v) for r, v in zip(matched, ref, strict=True)]
        values = {"mae": mean(errors)}
        if field == "cd":
            values["mape_pct"] = 100 * mean(
                e / v for e, v in zip(errors, ref, strict=True)
            )
        if name != "3d":
            values["improved_vs_3d"] = sum(
                e < abs(r[field]["3d"] - v)
                for r, v, e in zip(matched, ref, errors, strict=True)
            )
        stats[name] = values
    return stats


def summary(vehicles, ports):
    result = {}
    for level in ("preview", "standard"):
        for tail in (False, True):
            subset = [
                v
                for v in vehicles
                if v["level"] == level and (v["radius_ratio"] < 1) == tail
            ]
            rows = [row for v in subset for row in v["rows"]]
            name = "boattail" if tail else "square"
            result[f"{level}_{name}"] = metrics(rows, "cd")
            if level == "preview":
                result[f"{level}_{name}_mach_0.9"] = metrics(
                    [r for r in rows if r["mach"] == 0.9], "cd"
                )
            if tail:
                # Error in the increment relative to the matched square base.
                diff = []
                for v in subset:
                    square = next(
                        u
                        for u in vehicles
                        if u["level"] == level
                        and u["ld"] == v["ld"]
                        and u["radius_ratio"] == 1
                    )
                    for a, b in zip(v["rows"], square["rows"], strict=True):
                        diff.append(
                            {
                                k: abs(
                                    (a["cd"][k] - b["cd"][k])
                                    - (a["measured_cd"] - b["measured_cd"])
                                )
                                for k in a["cd"]
                            }
                        )
                result[f"{level}_boattail_delta_mae"] = {
                    k: mean(d[k] for d in diff) for k in diff[0]
                }
    for port in ports:
        result["edge_cp_" + port["configuration"]] = metrics(port["rows"], "cp")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    if not args.collect:
        if executable() is None:
            parser.error("Install SU2 8.6.0 or set SU2_RUN.")
        args.work_dir.mkdir(parents=True)
    with ThreadPoolExecutor(args.workers) as pool:
        jobs = [
            pool.submit(vehicle, args, level, ld, r)
            for level in ("preview", "standard")
            for ld, ratios in MEASURED.items()
            for r in ratios
        ]
        edge = [pool.submit(taps, args, label) for label in EDGE_CP]
        vehicles = [job.result() for job in jobs]
        ports = [job.result() for job in edge]
    out = dict(
        solver="SU2 8.6.0",
        gmsh="5.0.0",
        threads_per_solver=1,
        total_cd_source="NACA RM L53I01, Figs. 3-4 (approximate, +/-0.005 Cd)",
        edge_cp_source="NACA TN 3372, Figs. 10-11 (approximate, local ports only)",
        summary=summary(vehicles, ports),
        total_cd=vehicles,
        edge_cp=ports,
    )
    args.output.write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
