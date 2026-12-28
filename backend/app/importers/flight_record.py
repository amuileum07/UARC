"""Read the climb of one flight from an altimeter's CSV."""

import csv
import hashlib
import io
from math import isfinite
from pathlib import Path

import numpy as np

from app.importers.measurements import MAX_BYTES
from app.schemas import FlightRecord

HEIGHTS = {"altitude_m": 1.0, "altitude_ft": 0.3048}
LIMIT = 200


def read_flight_record(path: Path) -> FlightRecord:
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or b"\0" in raw:
        raise ValueError("UTF-8 CSV는 2 MiB 이하여야 합니다.")
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    rows = []
    try:
        header = [c.strip().lower() for c in next(reader, [])]
        found = [c for c in HEIGHTS if c in header]
        if header.count("time_s") != 1 or len(found) != 1:
            raise ValueError(
                "CSV 첫 행에 time_s와 altitude_m(또는 altitude_ft) 열이 필요합니다."
            )
        columns = header.index("time_s"), header.index(found[0])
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
    except csv.Error as exc:
        raise ValueError("CSV 구문 오류") from exc
    if len(rows) < 8:
        raise ValueError("데이터가 여덟 행 이상 필요합니다.")
    times, heights = np.array(rows).T
    heights = heights * HEIGHTS[found[0]]
    return climb_record(times, heights, path.name, hashlib.sha256(raw).hexdigest())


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
