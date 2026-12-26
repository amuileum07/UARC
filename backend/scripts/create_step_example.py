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
    boattail=False,
    transition=False,
    step=False,
    tip_thickness=2.0,
):
    """Build the fixture in mm; its cylinder base is z=0 before any rotation.

    boattail adds a 25→18 mm cone below the base. transition ends the 25 mm tube
    in a 25→32 mm cone, a 32 mm payload tube and a nose of that diameter. step
    replaces the cone by an abrupt diameter change.
    """
    from math import cos

    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakePrism,
    )
    from OCP.collections import Array1_gp_Pnt
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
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

    def airfoil_wire(x_r, z_te, z_le, half_t):
        """NACA 4-digit thickness form with a closed trailing edge."""
        chord = z_le - z_te
        wire = BRepBuilderAPI_MakeWire()
        for sign in (1, -1):
            points = Array1_gp_Pnt(1, 25)
            for i in range(25):
                x = (1 - cos(pi * i / 24)) / 2
                y = 10 * (
                    0.2969 * sqrt(x)
                    - 0.1260 * x
                    - 0.3516 * x**2
                    + 0.2843 * x**3
                    - 0.1036 * x**4
                )
                y = 0.0 if i in (0, 24) else y
                points.SetValue(i + 1, gp_Pnt(x_r, sign * half_t * y, z_le - x * chord))
            curve = GeomAPI_PointsToBSpline(points).Curve()
            wire.Add(BRepBuilderAPI_MakeEdge(curve).Edge())
        return wire.Wire()

    def section_wire(x_r, z_te, z_le, half_t):
        if fin_section == "airfoil":
            return airfoil_wire(x_r, z_te, z_le, half_t)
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
        elif fin_section == "beveled":
            # Two-angle leading bevel, short trailing bevel and a blunt rear edge.
            upper = [(0, 0.0), (0.1, 0.6), (0.3, 1.0), (0.85, 1.0), (1, 0.3)]
            ring = [(x_r, h * half_t, z_le - x * chord) for x, h in upper]
            ring += [(x_r, -y, z) for _, y, z in reversed(ring[1:])]
        elif fin_section == "square":
            ring = [
                (x_r, y, z)
                for y, z in (
                    (-half_t, z_te),
                    (-half_t, z_le),
                    (half_t, z_le),
                    (half_t, z_te),
                )
            ]
        elif fin_section == "one_sided":
            ring = [
                (x_r, -half_t, z_te),
                (x_r, -half_t, z_le),
                (x_r, half_t, z_le - 0.3 * chord),
                (x_r, half_t, z_te + 0.3 * chord),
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
    front, radius = 600, 25

    def frustum(low, high, z, height):
        cone = BRepPrimAPI_MakeCone(low, high, height).Shape()
        if hollow:
            cone = BRepAlgoAPI_Cut(
                cone, BRepPrimAPI_MakeCone(low - 1, high - 1, height).Shape()
            ).Shape()
        parts.append(offset(cone, 0, 0, z))

    if boattail:
        frustum(18, 25, -50, 50)
    if transition or step:
        front, radius = (650, 32) if transition else (600, 32)
        if transition:
            frustum(25, 32, 600, 50)
        bay = BRepPrimAPI_MakeCylinder(32, 200).Shape()
        if hollow:
            bay = BRepAlgoAPI_Cut(
                bay, BRepPrimAPI_MakeCylinder(31, 200).Shape()
            ).Shape()
        parts.append(offset(bay, 0, 0, front))
        front += 200
    if ogive:
        parts.append(offset(solid_ogive(), 0, 0, 600))
    elif nose:
        cone = BRepPrimAPI_MakeCone(radius, 0, 200).Shape()
        if hollow:
            bore = 200 * (radius - 1) / radius
            cone = BRepAlgoAPI_Cut(
                cone, BRepPrimAPI_MakeCone(radius - 1, 0, bore).Shape()
            ).Shape()
        parts.append(offset(cone, 0, 0, front))
    for i in range(count):
        if fin_section == "square" and tip_thickness == 2:
            profile = BRepBuilderAPI_MakePolygon()
            if ellipse:
                from math import sin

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
            loft.AddWire(section_wire(90.0, 50.0, 110.0, tip_thickness / 2))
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
    parser.add_argument("--boattail", action="store_true")
    parser.add_argument("--transition", action="store_true")
    parser.add_argument("--tip-thickness", type=float, default=2.0, help="mm")
    parser.add_argument(
        "--fin-section",
        choices=("square", "double_wedge", "hexagonal", "airfoil", "beveled"),
        default="square",
    )
    args = parser.parse_args()
    raw = sample_step(
        fused=args.fused,
        rotated=args.rotated,
        ogive=args.ogive,
        fin_section=args.fin_section,
        boattail=args.boattail,
        transition=args.transition,
        tip_thickness=args.tip_thickness,
    )
    with args.output.open("xb") as f:
        f.write(raw)
