"""Optional Open CASCADE tessellation in a separate process, with a private cwd."""

import io
import json
import math
import sys
from pathlib import Path


def cylinder_faces(solid, number):
    """Keep exact cylinder axes and trims even in a fused or rotated airframe."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    faces = TopExp_Explorer(solid, TopAbs_FACE)
    while faces.More():
        surface = BRepAdaptor_Surface(TopoDS.Face(faces.Current()))
        faces.Next()
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surface.Cylinder()
        axis = cyl.Axis()
        start = axis.Location().Coord()
        direction = axis.Direction().Coord()
        ends = [
            [(a + t * b) / 1000 for a, b in zip(start, direction, strict=True)]
            for t in (surface.FirstVParameter(), surface.LastVParameter())
        ]
        yield [
            number,
            *ends,
            cyl.Radius() / 1000,
            surface.LastUParameter() - surface.FirstUParameter(),
        ]


def curved_faces(solid, number):
    """Mid-points of faces that bend along an isoparametric line.

    Lofted flat bevels are stored as B-splines, so the surface type alone cannot
    separate a faceted fin from an airfoil. Straight rulings are not curved.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    faces = TopExp_Explorer(solid, TopAbs_FACE)
    while faces.More():
        surface = BRepAdaptor_Surface(TopoDS.Face(faces.Current()))
        faces.Next()
        if surface.GetType() == GeomAbs_Plane:
            continue
        u0, u1 = surface.FirstUParameter(), surface.LastUParameter()
        v0, v1 = surface.FirstVParameter(), surface.LastVParameter()
        u, v = (u0 + u1) / 2, (v0 + v1) / 2
        steps = (0, 0.25, 0.5, 0.75, 1)
        lines = (
            [surface.Value(u0 + f * (u1 - u0), v).Coord() for f in steps],
            [surface.Value(u, v0 + f * (v1 - v0)).Coord() for f in steps],
        )
        if any(_bend(line) > 0.001 for line in lines):
            yield [number, *(c / 1000 for c in surface.Value(u, v).Coord())]


def _bend(points):
    """Largest distance from the end-to-end chord, relative to its length."""
    start, end = points[0], points[-1]
    chord = math.dist(start, end)
    size = max(math.dist(start, p) for p in points)
    if size < 1e-6:
        return 0.0
    if chord < 1e-3 * size:
        return 1.0
    axis = [(b - a) / chord for a, b in zip(start, end, strict=True)]
    worst = 0.0
    for point in points[1:-1]:
        offset = [b - a for a, b in zip(start, point, strict=True)]
        along = sum(a * b for a, b in zip(offset, axis, strict=True))
        worst = max(worst, sum(c * c for c in offset) - along * along)
    return math.sqrt(max(worst, 0.0)) / chord


def convert(data: bytes, index: int, airframe: bool = False):
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.StlAPI import StlAPI_Writer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    reader = STEPControl_Reader()
    if reader.ReadStream("model.step", io.BytesIO(data)) != IFSelect_RetDone:
        raise ValueError("STEP 파일을 읽지 못했습니다.")
    reader.SetSystemLengthUnit(1.0)  # OCCT transfer coordinates in mm.
    if not reader.TransferRoots():
        raise ValueError("STEP 형상을 변환하지 못했습니다.")
    explorer = TopExp_Explorer(reader.OneShape(), TopAbs_SOLID)
    bodies = []
    while explorer.More():
        if len(bodies) >= 128:
            raise ValueError("STEP은 솔리드 128개까지 지원합니다.")
        bodies.append(explorer.Current())
        explorer.Next()
    if not bodies:
        raise ValueError("STEP에 닫힌 솔리드가 없습니다.")
    if index > len(bodies):
        raise ValueError(f"이 STEP 파일의 솔리드 번호는 1–{len(bodies)}입니다.")
    volumes = {}
    cylinders = []
    curved = []
    total = 0
    for number, solid in enumerate(bodies, 1):
        if index and number != index:
            continue
        if airframe:
            cylinders.extend(cylinder_faces(solid, number))
            curved.extend(curved_faces(solid, number))
            if len(cylinders) > 4096 or len(curved) > 20000:
                raise ValueError(
                    "원통면 또는 곡면이 너무 많습니다. 외형 중심의 STEP을 사용하세요."
                )
        props = GProp_GProps()
        # Adaptive: the default rule misses 1-3% on lofted airfoil surfaces.
        BRepGProp.VolumeProperties_s(solid, props, 1e-5, True, False)
        volume = abs(props.Mass()) * 1e-9
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError("STEP 솔리드의 부피를 확인하세요.")
        # Long curved noses can exceed the mesh budget even for one face.
        # Bound the retries and keep the original accuracy for mass-only CAD.
        for deflection in (0.025, 0.05, 0.1, 0.2) if airframe else (0.025,):
            if deflection > 0.025:
                BRepTools.Clean_s(solid)
            mesh = BRepMesh_IncrementalMesh(solid, deflection, False, 0.2, False)
            writer = StlAPI_Writer()
            writer.ASCIIMode = False
            buffer = io.BytesIO()
            if not mesh.IsDone() or not writer.Write(solid, buffer):
                raise ValueError("STEP을 삼각형으로 변환하지 못했습니다.")
            raw = buffer.getvalue()
            count = (len(raw) - 84) // 50
            if count <= 20000:
                break
        total += count
        if count > 20000 or (not airframe and total > 20000):
            raise ValueError(
                "STEP 부품당 삼각형 한도는 20,000개입니다. 형상을 단순화하세요."
            )
        if total > 100000:
            raise ValueError(
                "전체 로켓의 삼각형 한도는 100,000개입니다. 형상을 단순화하세요."
            )
        Path(f"{number}.stl").write_bytes(raw)
        volumes[number] = volume
    return {"volumes": volumes, "cylinders": cylinders, "curved": curved}


def main(packages: str, index: str, *flags: str) -> None:
    """Read STEP from stdin and leave result.json and STL files in this folder."""
    if packages:
        sys.path.append(packages)
    try:
        result = convert(sys.stdin.buffer.read(), int(index), "--airframe" in flags)
    except (ImportError, OSError, AttributeError) as exc:
        result = {
            "error": "Open CASCADE를 불러오지 못했습니다. STL 파일도 사용할 수 "
            f"있습니다. ({str(exc)[:300]})"
        }
    except ValueError as exc:
        result = {"error": str(exc)}
    except RuntimeError:
        result = {"error": "Open CASCADE에서 STEP 변환에 실패했습니다."}
    Path("result.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
