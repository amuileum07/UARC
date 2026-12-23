"""Optional Open CASCADE tessellation in a separate process, with a private cwd."""

import io
import json
import math
import sys
from pathlib import Path


def convert(data: bytes, index: int):
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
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
    total = 0
    for number, solid in enumerate(bodies, 1):
        if index and number != index:
            continue
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(solid, props, True)
        volume = abs(props.Mass()) * 1e-9
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError("STEP 솔리드의 부피를 확인하세요.")
        mesh = BRepMesh_IncrementalMesh(solid, 0.025, False, 0.2, False)
        writer = StlAPI_Writer()
        writer.ASCIIMode = False
        buffer = io.BytesIO()
        if not mesh.IsDone() or not writer.Write(solid, buffer):
            raise ValueError("STEP을 삼각형으로 변환하지 못했습니다.")
        raw = buffer.getvalue()
        total += (len(raw) - 84) // 50
        if total > 20000:
            raise ValueError(
                "삼각형이 20,000개를 넘습니다. 개별 솔리드 또는 단순화한 STL을 사용하세요."
            )
        Path(f"{number}.stl").write_bytes(raw)
        volumes[number] = volume
    return {"volumes": volumes}


if __name__ == "__main__":
    try:
        result = convert(sys.stdin.buffer.read(), int(sys.argv[1]))
    except (ImportError, OSError, AttributeError):
        result = {
            "error": "STEP 가져오기에는 cadquery-ocp-novtk 8.0.1.1.0이 필요합니다. STL 파일도 사용할 수 있습니다."
        }
    except ValueError as exc:
        result = {"error": str(exc)}
    except RuntimeError:
        result = {"error": "Open CASCADE에서 STEP 변환에 실패했습니다."}
    Path("result.json").write_text(json.dumps(result), encoding="utf-8")
