"""Generate a synthetic STEP rocket in mm for importer tests and desktop demos."""

import argparse
from io import BytesIO
from math import pi, sqrt
from pathlib import Path


def solid_ogive():
    """A curved spline revolution with no conical or cylindrical nose face."""
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.collections import Array1_gp_Pnt
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt

    origin, base, tip = gp_Pnt(), gp_Pnt(25, 0, 0), gp_Pnt(0, 0, 200)
    rho = (25**2 + 200**2) / 50
    points = Array1_gp_Pnt(1, 21)
    for i in range(21):
        z = i * 10
        points.SetValue(i + 1, gp_Pnt(sqrt(rho**2 - z**2) + 25 - rho, 0, z))
    arc = GeomAPI_PointsToBSpline(points).Curve()
    wire = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(origin, base).Edge(),
        BRepBuilderAPI_MakeEdge(arc).Edge(),
        BRepBuilderAPI_MakeEdge(tip, origin).Edge(),
    ).Wire()
    face = BRepBuilderAPI_MakeFace(wire).Face()
    return BRepPrimAPI_MakeRevol(face, gp_Ax1(origin, gp_Dir(0, 0, 1))).Shape()


def sample_step(
    *,
    count=4,
    fused=False,
    rotated=False,
    hollow=True,
    ellipse=False,
    nose=True,
    ogive=False,
    internal=False,
    skew=False,
    split=False,
    fin_section="square",
):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Transform,
    )
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakePrism,
    )
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def offset(shape, x, y, z):
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(x, y, z))
        return BRepBuilderAPI_Transform(shape, t, True).Shape()

    def turn(shape, axis, angle):
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(), gp_Dir(*axis)), angle)
        return BRepBuilderAPI_Transform(shape, t, True).Shape()

    def section_wire(x_r, z_te, z_le, half_t):
        poly = BRepBuilderAPI_MakePolygon()
        chord = z_le - z_te
        if fin_section == "double_wedge":
            zm = 0.5 * (z_te + z_le)
            ring = [
                (x_r, 0.0, z_te),
                (x_r, -half_t, zm),
                (x_r, 0.0, z_le),
                (x_r, half_t, zm),
            ]
        elif fin_section == "hexagonal":
            z1, z2 = z_te + 0.25 * chord, z_le - 0.25 * chord
            ring = [
                (x_r, 0.0, z_te),
                (x_r, -half_t, z1),
                (x_r, -half_t, z2),
                (x_r, 0.0, z_le),
                (x_r, half_t, z2),
                (x_r, half_t, z1),
            ]
        else:
            raise ValueError(f"Unsupported fin_section: {fin_section}")
        for px, py, pz in ring:
            poly.Add(gp_Pnt(px, py, pz))
        poly.Close()
        return poly.Wire()

    parts = []
    for z, height in [(0, 300), (300, 300)] if split else [(0, 600)]:
        tube = BRepPrimAPI_MakeCylinder(25, height).Shape()
        if hollow:
            tube = BRepAlgoAPI_Cut(
                tube, BRepPrimAPI_MakeCylinder(24, height).Shape()
            ).Shape()
        parts.append(offset(tube, 0, 0, z))
    if ogive:
        parts.append(offset(solid_ogive(), 0, 0, 600))
    elif nose:
        cone = BRepPrimAPI_MakeCone(25, 0, 200).Shape()
        if hollow:
            cone = BRepAlgoAPI_Cut(
                cone, BRepPrimAPI_MakeCone(24, 0, 192).Shape()
            ).Shape()
        parts.append(offset(cone, 0, 0, 600))
    for i in range(count):
        if fin_section == "square":
            profile = BRepBuilderAPI_MakePolygon()
            if ellipse:
                from math import cos, sin

                vertices = [
                    (25 + 65 * sin(j * pi / 32), 80 + 60 * cos(j * pi / 32))
                    for j in range(33)
                ]
            else:
                # A short inner tab lets the fused fixture have a genuine shared boundary.
                root = 24.6 if fused else 25
                vertices = [(root, 20), (90, 50), (90, 110), (root, 140)]
            for x, z in vertices:
                profile.Add(gp_Pnt(x, -1, z))
            profile.Close()
            face = BRepBuilderAPI_MakeFace(profile.Wire()).Face()
            fin = BRepPrimAPI_MakePrism(face, gp_Vec(0, 2, 0)).Shape()
        else:
            if ellipse:
                raise ValueError("Beveled fin sections require trapezoidal fins.")
            root = 24.5 if fused else 24.8
            loft = BRepOffsetAPI_ThruSections(True, True)
            loft.AddWire(section_wire(root, 20.0, 140.0, 1.0))
            loft.AddWire(section_wire(90.0, 50.0, 110.0, 1.0))
            loft.Build()
            fin = loft.Shape()
        parts.append(
            turn(fin, (0, 0, 1), 2 * pi * i / count + (0.21 if skew and i == 0 else 0))
        )
    if fused:
        outer = parts[0]
        for part in parts[1:]:
            outer = BRepAlgoAPI_Fuse(outer, part).Shape()
        parts = [outer]
    if internal:
        parts.append(offset(BRepPrimAPI_MakeCylinder(12, 80).Shape(), 0, 0, 220))
    writer = STEPControl_Writer()
    for part in reversed(parts):
        if rotated:
            part = offset(turn(part, (1, 2, -1), 2.55), -310, 190, 51)
        if writer.Transfer(part, STEPControl_AsIs) != IFSelect_RetDone:
            raise RuntimeError("STEP transfer failed.")
    buffer = BytesIO()
    if writer.WriteStream(buffer) != IFSelect_RetDone:
        raise RuntimeError("STEP export failed.")
    return buffer.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fused", action="store_true")
    parser.add_argument("--rotated", action="store_true")
    parser.add_argument("--ogive", action="store_true")
    parser.add_argument(
        "--fin-section",
        choices=("square", "double_wedge", "hexagonal"),
        default="square",
    )
    args = parser.parse_args()
    raw = sample_step(
        fused=args.fused,
        rotated=args.rotated,
        ogive=args.ogive,
        fin_section=args.fin_section,
    )
    with args.output.open("xb") as f:
        f.write(raw)
