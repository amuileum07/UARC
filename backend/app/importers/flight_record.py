"""Read barometric flight records with optional, synchronized GNSS fixes."""

import csv
import hashlib
import io
from math import cos, isfinite, radians
from pathlib import Path

import numpy as np

from app.importers.measurements import MAX_BYTES
from app.schemas import FlightRecord
from app.schemas.recovery import MAX_SAMPLES, RecoveryRecord

HEIGHTS = {"altitude_m": 1.0, "altitude_ft": 0.3048}
LIMIT = 200
# Pad time kept before the apogee when a log is too long to keep whole.
BEFORE_APOGEE_S = 300.0


def relative_fixes(fixes: np.ndarray) -> np.ndarray:
    """Launch-relative east/north in metres, using the first valid pad fix."""
    if not len(fixes):
        return np.empty((0, 3))
    time, lat, lon = fixes.T
    if np.any(abs(lat) > 90) or np.any(abs(lon) > 180):
        raise ValueError("비행 기록의 위도 또는 경도가 범위를 벗어났습니다.")
    east = ((lon - lon[0] + 180) % 360 - 180) * 111320 * cos(radians(lat[0]))
    return np.column_stack([time, east, (lat - lat[0]) * 110950])


def _thin(rows):
    # Keep the first reading in each 0.2 s bin. Appending a later observation
    # cannot change earlier bins. Preserve the final measurement for scoring.
    if len(rows) < 2:
        return [tuple(row) for row in rows]
    bins = np.floor(rows[:, 0] * 5)
    keep = np.r_[True, np.diff(bins) > 0]
    keep[-1] = True
    return [tuple(row) for row in rows[keep]]


def _flight_only(heights, fixes):
    """Drop the wait on the pad and the time on the ground from a long log."""
    if max(len(heights), len(fixes)) <= MAX_SAMPLES:
        return heights, fixes
    rows = np.asarray(heights)
    # The median of five keeps a pressure spike from passing for the apogee.
    smooth = np.median(np.lib.stride_tricks.sliding_window_view(rows[:, 1], 5), axis=1)
    first = rows[np.argmax(smooth) + 2, 0] - BEFORE_APOGEE_S
    heights = [row for row in heights if row[0] >= first][:MAX_SAMPLES]
    last = heights[-1][0]
    fixes = [row for row in fixes if first <= row[0] <= last]
    return heights, fixes[:MAX_SAMPLES]


def recovery_record(
    heights,
    fixes,
    *,
    reference: str = "barometric",
    triggers: dict[str, float] | None = None,
    openings: dict[str, float] | None = None,
    descent_mass_kg: float | None = None,
) -> RecoveryRecord:
    heights, fixes = _flight_only(_thin(np.asarray(heights)), _thin(np.asarray(fixes)))
    return RecoveryRecord(
        heights=heights,
        fixes=fixes,
        reference=reference,
        triggers=triggers or {},
        openings=openings or {},
        descent_mass_kg=descent_mass_kg,
    )


def read_flight_record(path: Path) -> FlightRecord:
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or b"\0" in raw:
        raise ValueError("UTF-8 CSV는 2 MiB 이하여야 합니다.")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    rows = []
    fixes = []
    triggers, openings = {}, {}
    mass = None
    try:
        header = [c.strip().lower() for c in next(reader, [])]
        found = [c for c in HEIGHTS if c in header]
        if header.count("time_s") != 1 or len(found) != 1:
            raise ValueError(
                "CSV 첫 행에 time_s와 altitude_m(또는 altitude_ft) 열이 필요합니다."
            )
        columns = header.index("time_s"), header.index(found[0])
        pairs = [("east_m", "north_m"), ("latitude_deg", "longitude_deg")]
        chosen = [pair for pair in pairs if any(c in header for c in pair)]
        if len(chosen) > 1 or (chosen and any(header.count(c) != 1 for c in chosen[0])):
            raise ValueError(
                "east_m과 north_m 또는 latitude_deg와 longitude_deg 중 한 쌍만 사용하세요."
            )
        fields = {c: i for i, c in enumerate(header)}
        for row in reader:
            if not any(row):
                continue
            try:
                values = tuple(float(row[i]) for i in columns)
            except (ValueError, IndexError) as exc:
                raise ValueError(
                    f"CSV {reader.line_num}행에 숫자가 필요합니다."
                ) from exc
            if not all(isfinite(v) for v in values):
                raise ValueError(f"CSV {reader.line_num}행에 유한한 수가 필요합니다.")
            if rows and values[0] < rows[-1][0]:
                raise ValueError(
                    f"CSV {reader.line_num}행의 시각이 앞 행보다 빠릅니다."
                )
            if not rows or values[0] > rows[-1][0]:
                rows.append(values)
            else:
                continue
            cells = {key: row[i].strip() for key, i in fields.items() if i < len(row)}
            if chosen:
                x, y = (cells.get(c, "") for c in chosen[0])
                if x or y:
                    if not x or not y or not all(isfinite(float(s)) for s in (x, y)):
                        raise ValueError("위치 한 점에 유한한 좌표 두 개가 필요합니다.")
                    if chosen[0] == pairs[0] or float(x) or float(y):
                        fixes.append((values[0], float(x), float(y)))
            for key, events in (("chute_signal", triggers), ("chute_open", openings)):
                if name := cells.get(key):
                    if name in events:
                        raise ValueError(
                            "낙하산별 신호 및 완전 전개 시각을 각각 한 번만 기록하세요."
                        )
                    events[name] = values[0]
            if item := cells.get("descent_mass_kg"):
                if mass is not None and mass != float(item):
                    raise ValueError(
                        "한 기록에는 하강 질량을 한 가지 값으로 입력하세요."
                    )
                mass = float(item)
    except csv.Error as exc:
        raise ValueError("CSV 구문 오류") from exc
    if len(rows) < 8:
        raise ValueError("데이터가 여덟 행 이상 필요합니다.")
    times, heights = np.array(rows).T
    heights = heights * HEIGHTS[found[0]]
    record = climb_record(times, heights, path.name, hashlib.sha256(raw).hexdigest())
    if heights[-1] < record.apogee_m - 10:
        if chosen and chosen[0] == pairs[1]:
            if fixes:
                first = np.searchsorted(times, fixes[0][0])
                if np.max(np.abs(heights[: first + 1])) > 10:
                    raise ValueError("위경도 기록은 발사 전 위치가 필요합니다.")
            fixes = relative_fixes(np.asarray(fixes))
        record.recovery = recovery_record(
            np.column_stack([times, heights]),
            fixes,
            triggers=triggers,
            openings=openings,
            descent_mass_kg=mass,
        )
    return record


def climb_record(times, heights, filename: str, digest: str) -> FlightRecord:
    """Keep the climb, from the first metres to the apogee."""
    # A running median of half a second drops single pressure spikes.
    half = min(10, int(0.25 / max(float(np.median(np.diff(times))), 1e-3)))
    padded = np.pad(heights, half, mode="reflect")
    smooth = np.median(
        np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1), axis=1
    )
    apogee = float(smooth.max())
    # Whole metres hold the top reading for a while: the apogee is in its middle.
    highest = np.flatnonzero(smooth == apogee)
    top = int(highest[len(highest) // 2])
    low = np.flatnonzero(smooth[:top] <= 0.01 * apogee)
    if apogee < 20 or not len(low):
        raise ValueError(
            "발사대에서 0으로 맞춘 고도가 필요합니다. 발사 전부터 최고점까지의 기록을 넣으세요."
        )
    # Time starts when the climb passes 1% of the apogee, as in the simulation.
    first = int(low[-1])
    share = (0.01 * apogee - smooth[first]) / (smooth[first + 1] - smooth[first])
    start = float(times[first] + share * (times[first + 1] - times[first]))
    rows = [(0.0, 0.01 * apogee)]
    climbing = slice(first + 1, top + 1)
    rows += zip(times[climbing] - start, smooth[climbing], strict=True)
    if len(rows) < 8:
        raise ValueError("상승 구간의 기록이 여덟 행 이상 필요합니다.")
    gaps = np.diff([t for t, _ in rows])
    if len(rows) > LIMIT:
        keep = np.unique(np.linspace(0, len(rows) - 1, LIMIT).round().astype(int))
        rows = [rows[i] for i in keep]
    rows = [(float(t), float(h)) for t, h in rows]
    if rows[1][0] - rows[0][0] < 1e-6:
        del rows[1]
    return FlightRecord(
        filename=filename,
        sha256=digest,
        observations=len(times),
        climb=rows,
        interval_s=max(float(np.median(gaps)), 1e-3),
    )
