"""Bounded STL reader. Store indexed geometry in SI units in the design."""

import hashlib
import struct
from math import isfinite
from pathlib import Path
from uuid import uuid4

from app.schemas.design import CadPartDesign, CadSolid, RocketDesign

LIMIT = 8 * 1024 * 1024
MAX_FACES = 20000
UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254}


def _ascii(raw: bytes):
    lines = (line.strip() for line in raw.splitlines() if line.strip())

    def expect(prefix: bytes, fields: int = 0):
        line = next(lines, b"").split()
        keys = prefix.split()
        if line[: len(keys)] != keys or len(line) != len(keys) + fields:
            raise ValueError("STL 삼각형 형식이 올바르지 않습니다.")
        return line[len(keys) :]

    if next(lines, b"").split(maxsplit=1)[:1] != [b"solid"]:
        raise ValueError("ASCII 또는 바이너리 STL을 선택하세요.")
    for line in lines:
        tokens = line.split()
        if tokens[0] == b"endsolid":
            if next(lines, None) is not None:
                raise ValueError("STL 한 파일에 한 개의 솔리드만 지원합니다.")
            return
        if tokens[:2] != [b"facet", b"normal"] or len(tokens) != 5:
            raise ValueError("STL facet normal이 필요합니다.")
        expect(b"outer loop")
        yield [tuple(map(float, expect(b"vertex", 3))) for _ in range(3)]
        expect(b"endloop")
        expect(b"endfacet")
    raise ValueError("STL endsolid가 없습니다.")


def _triangles(raw: bytes):
    if len(raw) >= 84 and 84 + 50 * struct.unpack_from("<I", raw, 80)[0] == len(raw):
        for face in struct.iter_unpack("<12x9f2x", memoryview(raw)[84:]):
            yield (face[:3], face[3:6], face[6:])
    else:
        yield from _ascii(raw)


def read_stl(path: Path, unit: str) -> CadSolid:
    if path.suffix.lower() != ".stl" or unit not in UNITS:
        raise ValueError("STL 파일과 좌표 단위를 확인하세요.")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("STL 파일은 8 MiB 이하여야 합니다.")
    vertices = {}
    faces = []
    for triangle in _triangles(raw):
        if len(faces) >= MAX_FACES:
            raise ValueError("STL은 삼각형 20,000개까지 지원합니다.")
        face = []
        for vertex in triangle:
            point = tuple(v * UNITS[unit] for v in vertex)
            if not all(isfinite(v) for v in point):
                raise ValueError("STL 좌표에 유한한 숫자가 필요합니다.")
            face.append(vertices.setdefault(point, len(vertices)))
        # A cone tip is meshed with sides of zero length. Its neighbors already meet
        # without that triangle, so the solid stays closed.
        if len(set(face)) == 3:
            faces.append(tuple(face))
    return CadSolid(
        filename=path.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        source_unit=unit,
        vertices_m=list(vertices),
        faces=faces,
    )


def add_stl(
    design: RocketDesign, path: Path, unit: str, material: str
) -> CadPartDesign:
    return make_part(design, path.stem, material, [read_stl(path, unit)])


def make_part(
    design: RocketDesign, name: str, material: str, solids: list[CadSolid]
) -> CadPartDesign:
    from app.cad import solid_properties
    from app.design import aft_end
    from app.storage import MAX_PAYLOAD_BYTES

    part = CadPartDesign(
        id=uuid4().hex,
        name=name[:128],
        material=material,
        position=0,
        solid=solids[0],
        other_solids=solids[1:],
    )
    payload = design.model_copy(
        update={"components": [*design.components, part]}
    ).model_dump_json()
    if len(payload.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError("설계 파일은 2 MiB 이하여야 합니다.")
    validated = RocketDesign.model_validate_json(payload)
    densities = [validated.materials[material].density] * len(solids)
    _, _, _, profile, _, _ = solid_properties(part, densities)
    # The file's own origin is arbitrary. Start flush with the rear of the airframe
    # instead of centered on it, where half of the part would hang out behind.
    position = round(aft_end(design) - min(z for z, _ in profile), 9)
    return part.model_copy(update={"position": position})
