"""Generate a 3D exterior sector in a disposable Gmsh process. Coordinates in m."""

import json
import math
import sys
from itertools import pairwise
from pathlib import Path


def _body_radius(shape, x):
    """Closed body radius at a station aft of the nose, following the cones."""
    for (x0, r0), (x1, r1) in pairwise(shape["body"]):
        if x0 <= x <= x1:
            return r0 + (r1 - r0) * (x - x0) / (x1 - x0)
    return math.inf


def _fin_tool(occ, shape, points, lines):
    radius = shape["fin_radius"]
    # Over a boattail the hidden root must reach below the narrowest covered body.
    chord = (shape["fin"][0][0], shape["fin"][-1][0])
    covered = [x for x, _ in shape["body"] if chord[0] < x < chord[1]]
    depth = radius - min(radius, *(_body_radius(shape, x) for x in [*chord, *covered]))
    half = shape["thickness"] / 2
    fin = shape["fin"]
    section = shape.get("fin_section", "square")
    root = radius * 0.9 - depth
    if section == "square":
        polygon = points([*fin, (fin[-1][0], root), (fin[0][0], root)], -half)
        edges = lines([*polygon, polygon[0]])
        face = occ.addPlaneSurface([occ.addCurveLoop(edges)])
        slab = occ.extrude([(2, face)], 0, 0, 2 * half)
        return [t for t in slab if t[0] == 3]
    if len(fin) not in (3, 4):
        raise ValueError("쐐기·육각 핀 단면은 사다리꼴 또는 삼각 핀에서만 지원합니다.")
    span_radius = shape["span_radius"]
    span = span_radius - radius
    x_le0, x_te0 = fin[0][0], fin[-1][0]
    x_le1, x_te1 = fin[1][0], fin[-2][0]
    c0, c1 = x_te0 - x_le0, x_te1 - x_le1
    dy = 0.15 * radius + depth
    if c1 > c0:
        dy = min(dy, 0.4 * c0 * span / (c1 - c0))
    y_in = radius - dy
    t_in = (y_in - radius) / span
    x_le_in = x_le0 + t_in * (x_le1 - x_le0)
    x_te_in = x_te0 + t_in * (x_te1 - x_te0)
    # The hidden root must not reappear through a cone next to the fin.
    if min(_body_radius(shape, x) for x in (x_le_in, x_te_in)) < y_in:
        raise ValueError(
            "핀 뿌리가 급한 직경 변화 구간과 겹쳐 격자를 만들 수 없습니다."
        )

    def wire(x_le, x_te, y, z_half):
        chord = x_te - x_le
        if section == "double_wedge":
            xm = 0.5 * (x_le + x_te)
            ring = [
                occ.addPoint(x_le, y, 0.0),
                occ.addPoint(xm, y, z_half),
                occ.addPoint(x_te, y, 0.0),
                occ.addPoint(xm, y, -z_half),
            ]
        elif section == "hexagonal":
            bevel = shape.get("bevel", 0.25) * chord
            x1, x2 = x_le + bevel, x_te - bevel
            ring = [
                occ.addPoint(x_le, y, 0.0),
                occ.addPoint(x1, y, z_half),
                occ.addPoint(x2, y, z_half),
                occ.addPoint(x_te, y, 0.0),
                occ.addPoint(x2, y, -z_half),
                occ.addPoint(x1, y, -z_half),
            ]
        else:
            raise ValueError(f"Unsupported fin section: {section}")
        return occ.addCurveLoop(lines([*ring, ring[0]]))

    w_in = wire(x_le_in, x_te_in, y_in, half)
    if c1 <= 1e-9 * c0:
        eps_c = 1e-3 * c0
        w_tip = wire(x_le1 - 0.5 * eps_c, x_le1 + 0.5 * eps_c, span_radius, half * 1e-2)
    else:
        w_tip = wire(x_le1, x_te1, span_radius, half)
    loft = occ.addThruSections([w_in, w_tip], makeSolid=True, makeRuled=True)
    return [t for t in loft if t[0] == 3]


def _wall_markers(gmsh, shape, walls):
    """Separate CAD faces without cutting the volume or moving any nodes."""
    import numpy as np

    groups = {"rocket": [], "fins": [], "base": []}
    length = shape["length"]
    stations, radii = np.array(shape["body"]).T
    tol = 1e-6 * shape["radius"]
    for face in walls:
        _, xyz, _ = gmsh.model.mesh.getNodes(2, face, includeBoundary=True)
        x, y, z = xyz.reshape(-1, 3).T
        r = np.hypot(y, z)
        # Fins project beyond the local body radius, even on a boattail.
        # Exclude the curved nose from the piecewise linear radius test.
        if np.all(abs(x - length) <= tol) and np.max(r) <= radii[-1] + tol:
            kind = "base"
        elif np.any((x >= stations[0]) & (r > np.interp(x, stations, radii) + tol)):
            kind = "fins"
        else:
            kind = "rocket"
        groups[kind].append(face)
    if len(groups["base"]) != 1 or not groups["rocket"] or not groups["fins"]:
        raise ValueError("동체·핀·바닥의 압력 적분 면을 분리할 수 없습니다.")
    return groups


def build_mesh(gmsh, shape, level, *, split_walls=False):
    occ = gmsh.model.occ
    length = shape["length"]
    radius = shape["radius"]
    angle = math.pi / shape["count"]
    # x follows the freestream, y is radial in the fin mid-plane.
    far = max(2 * length, 12 * shape["span_radius"])
    xmin = -far
    xmax = length + 2 * far

    def points(coords, z=0.0):
        return [occ.addPoint(x, y, z) for x, y in coords]

    def lines(tags):
        return [occ.addLine(a, b) for a, b in zip(tags, tags[1:], strict=False)]

    nose = points(shape["nose"])
    body_line = shape["body"]
    base_radius = body_line[-1][1]
    outer = points(
        [
            *body_line[1:],
            (length, 0),
            (xmax, 0),
            (xmax, far),
            (xmin, far),
            (xmin, 0),
        ]
    )
    profile = occ.addLine(*nose) if len(nose) == 2 else occ.addSpline(nose)
    loop = occ.addCurveLoop([profile, *lines([nose[-1], *outer, nose[0]])])
    plane = occ.addPlaneSurface([loop])
    wedge = occ.revolve([(2, plane)], 0, 0, 0, 1, 0, 0, angle)
    volume = [t for t in wedge if t[0] == 3]
    # Extend the root into the solid body: a flat or beveled fin merely tangent
    # to a cylinder would leave an artificial gap at the root.
    tool = _fin_tool(occ, shape, points, lines)
    result, _ = occ.cut(volume, tool)
    if len(result) != 1 or result[0][0] != 3:
        raise ValueError("Expected one connected external flow volume.")
    occ.synchronize()
    surfaces = {"symmetry": [], "farfield": [], "rocket": []}
    eps = 1e-6 * length
    for _, face in gmsh.model.getBoundary(result, oriented=False):
        x, y, z = occ.getCenterOfMass(2, face)
        if abs(z) < eps or abs(z * math.cos(angle) - y * math.sin(angle)) < eps:
            kind = "symmetry"
        elif x < xmin + eps or x > xmax - eps or math.hypot(y, z) > 0.8 * far:
            kind = "farfield"
        else:
            kind = "rocket"
        surfaces[kind].append(face)
    if (
        len(surfaces["farfield"]) != 3
        or len(surfaces["symmetry"]) != 2
        or len(surfaces["rocket"]) < 5
    ):
        raise ValueError("Could not separate farfield, body, fins and symmetry planes.")
    for index, tag in enumerate(surfaces.pop("symmetry")):
        gmsh.model.addPhysicalGroup(2, [tag], name=f"sym{index}")
    gmsh.model.addPhysicalGroup(2, surfaces["farfield"], name="farfield")
    if not split_walls:
        gmsh.model.addPhysicalGroup(2, surfaces["rocket"], name="rocket")
    gmsh.model.addPhysicalGroup(3, [result[0][1]], name="fluid")
    for option, value in {
        "Mesh.MeshSizeFromPoints": 0,
        "Mesh.MeshSizeFromCurvature": 0,
        "Mesh.MeshSizeExtendFromBoundary": 0,
        "Mesh.MeshSizeMax": far / 5,
        "Mesh.Algorithm3D": 1,
        "Mesh.Optimize": 1,
        "Mesh.SaveAll": 0,
        "Mesh.Binary": 0,
    }.items():
        gmsh.option.setNumber(option, value)
    h = radius * {"preview": 0.30, "standard": 0.19, "fine": 0.12}[level]
    field = gmsh.model.mesh.field
    size = field.add("MathEval")
    # Grade away from the airframe, nose apex, projecting fin, and near-base wake.
    fin = shape["fin"]
    half = shape["thickness"] / 2
    a = min(x for x, _ in fin)
    y = shape["span_radius"]
    nose_x = shape["nose"][-1][0]
    wake_len = 2.5 * radius
    body = f"Max(0, -x, x-{length}, Sqrt(y*y+z*z)-{radius})"
    b = max(length, *(x for x, _ in fin))
    blade = f"Max(0, {a}-x, x-{b}, y-{y}, z-{half})"
    wake = f"Max(0, {length}-x, x-{length + wake_len}, Sqrt(y*y+z*z)-{1.15 * radius})"
    apex = "Sqrt(x*x+y*y+z*z)"
    forebody = f"Max(0, -x, x-{nose_x}, Sqrt(y*y+z*z)-{1.05 * radius})"
    # A smaller base sheds a smaller wake: keep the same cells per base radius.
    aft_h = h * min(1, base_radius / radius)
    sizes = (
        f"Min({h}+0.28*Min({body},{blade}), {1.25 * aft_h}+0.30*{wake}, "
        f"Min({0.26 * h}+0.14*{apex}, {0.65 * h}+0.25*{forebody}))"
    )
    for (x0, r0), (x1, r1) in pairwise(body_line):
        if r0 != r1:
            cone = f"Max(0, {x0}-x, x-{x1}, Sqrt(y*y+z*z)-{1.05 * max(r0, r1)})"
            sizes = f"Min({sizes}, {0.65 * h * min(r0, r1) / radius}+0.25*{cone})"
    field.setString(size, "F", sizes)
    field.setAsBackgroundMesh(size)
    gmsh.model.mesh.generate(3)
    _, ids, _ = gmsh.model.mesh.getElements(dim=3)
    elements = sum(len(group) for group in ids)
    nodes = len(gmsh.model.mesh.getNodes()[0])
    if not 50 <= nodes <= 500000 or not 100 <= elements <= 2500000:
        raise ValueError("Volume mesh outside UARC limits.")
    worst = min(
        float(min(gmsh.model.mesh.getElementQualities(group, "minSICN")))
        for group in ids
    )
    if not math.isfinite(worst) or worst <= 0:
        raise ValueError("Inverted or degenerate cells in the volume mesh.")
    if split_walls:
        for name, tags in _wall_markers(gmsh, shape, surfaces["rocket"]).items():
            gmsh.model.addPhysicalGroup(2, tags, name=name)
    gmsh.write("flow.su2")
    return {
        "nodes": nodes,
        "cells": elements,
        "gmsh": gmsh.__version__,
        "min_sicn": worst,
    }


def main(packages: str) -> None:
    """Mesh geometry.json in this folder into flow.su2 and mesh.json."""
    if packages:
        sys.path.append(packages)
    import gmsh

    args = json.loads(Path("geometry.json").read_bytes())
    gmsh.initialize([], readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.NumThreads", 1)
        gmsh.model.add("airframe")
        mesh = build_mesh(
            gmsh,
            args["shape"],
            args["level"],
            split_walls=args.get("body_layers", "off") != "off",
        )
        Path("mesh.json").write_text(json.dumps(mesh), encoding="utf-8")
    finally:
        gmsh.finalize()


if __name__ == "__main__":
    main(*sys.argv[1:])
