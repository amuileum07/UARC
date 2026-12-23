"""Load numerical data from bounded, self-contained CSVs."""

import csv
import hashlib
import io
from math import isfinite
from pathlib import Path
from statistics import mean, stdev

from app.schemas.aerodynamics import ComponentDrag
from app.schemas.analysis import Dispersion, MeasurementEstimate

DRAG_COLUMNS = ("mach", "cd_base", "cd_modified", "reference_area_m2")
TRIAL_COLUMNS = ("wind_east_m_s", "wind_north_m_s", "airframe_mass_kg", "cd")
MAX_BYTES = 2 * 1024**2


def _read(path: Path, columns: tuple[str, ...], limit: int):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or b"\0" in raw:
        raise ValueError("UTF-8 CSV는 2 MiB 이하여야 합니다.")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    rows = []
    try:
        header = tuple(c.strip().lower() for c in next(reader, []))
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError("CSV 열을 확인하세요. " + ", ".join(columns))
        indices = [header.index(c) for c in columns]
        for row in reader:
            if not row:
                continue
            if len(row) != len(columns) or len(rows) >= limit:
                raise ValueError(
                    f"CSV {reader.line_num}행의 열 수 또는 최대 {limit}개 표본 제한을 확인하세요."
                )
            try:
                values = tuple(float(row[i]) for i in indices)
            except ValueError as exc:
                raise ValueError(
                    f"CSV {reader.line_num}행에 숫자가 필요합니다."
                ) from exc
            if not all(isfinite(v) for v in values):
                raise ValueError(f"CSV {reader.line_num}행에 유한한 수가 필요합니다.")
            rows.append(values)
    except csv.Error as exc:
        raise ValueError("CSV 구문 오류") from exc
    if len(rows) < 2:
        raise ValueError("데이터가 두 행 이상 필요합니다.")
    return rows, hashlib.sha256(raw).hexdigest()


def read_component_drag(path: Path) -> ComponentDrag:
    rows, digest = _read(path, DRAG_COLUMNS, 256)
    area = rows[0][3]
    curve = []
    for mach, base, modified, ref in rows:
        if not (ref == area and area > 0):
            raise ValueError("모든 해석에서 같은 양의 기준 면적을 사용하세요.")
        if not (0 <= base <= modified):
            raise ValueError("기본 Cd와 추가 항력은 음수일 수 없습니다.")
        curve.append((mach, modified - base))
    return ComponentDrag(
        filename=path.name, sha256=digest, reference_area_m2=area, mach_delta_cd=curve
    )


def read_measurements(path: Path) -> MeasurementEstimate:
    rows, digest = _read(path, TRIAL_COLUMNS, 10000)
    east, north, mass, drag = zip(*rows, strict=True)
    if min(mass) <= 0 or min(drag) <= 0:
        raise ValueError("기체 질량과 Cd가 양수여야 합니다.")
    return MeasurementEstimate(
        filename=path.name,
        sha256=digest,
        observations=len(rows),
        dispersion=Dispersion(
            wind_east_std_m_s=stdev(east),
            wind_north_std_m_s=stdev(north),
            mass_std_pct=100 * (stdev(mass) / mean(mass)),
            drag_std_pct=100 * (stdev(drag) / mean(drag)),
        ),
    )
