"""Telemetry decimation queries, sensor CSV writers, and atomic CSV exports."""

import csv
import os
import shutil
import tempfile
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator
from heapq import merge
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from typing import TextIO

import numpy as np

from app.schemas import (
    TELEMETRY_COLUMNS,
    CsvSource,
    MonteCarloTrial,
    SensorKind,
    TelemetryQuery,
    TelemetryResult,
)
from app.schemas.simulation import INSTRUMENT_COLUMNS
from app.storage_snapshots import sync_directory

_SENSOR_COLUMNS: dict[SensorKind, tuple[str, ...]] = {
    "barometer": ("pressure_pa",),
    "accelerometer": ("ax_m_s2", "ay_m_s2", "az_m_s2"),
    "gyroscope": ("wx_rad_s", "wy_rad_s", "wz_rad_s"),
}


def _sensor_stream(kind: SensorKind, data: np.ndarray) -> Iterator[tuple]:
    for row in data:
        yield float(row[0]), kind, row[1:]


def save_sensors(directory: Path, sensors: dict[SensorKind, np.ndarray]) -> None:
    """Merge sensor clocks in time order. Empty cells are unsampled channels."""
    columns = ["time_s"]
    for kind, names in _SENSOR_COLUMNS.items():
        if kind in sensors:
            columns.extend(names)
    streams = [_sensor_stream(kind, data) for kind, data in sensors.items()]
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=directory,
            prefix=".sensors.csv.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            for time, tick in groupby(
                merge(*streams, key=itemgetter(0)), key=itemgetter(0)
            ):
                row = {"time_s": time}
                for _, kind, values in tick:
                    row.update(zip(_SENSOR_COLUMNS[kind], values, strict=True))
                writer.writerow(row)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / "sensors.csv")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def query_telemetry(directory: Path, summary: dict, query: TelemetryQuery) -> dict:
    """Read memory-mapped telemetry with event- and extrema-preserving decimation."""
    data = np.load(
        directory / "telemetry.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    if data.ndim != 2 or data.shape[1] != len(TELEMETRY_COLUMNS):
        raise RuntimeError("Stored telemetry has an invalid shape.")

    def key(index: int) -> float:
        return float(data[index, 0])

    left = (
        0
        if query.start_time is None
        else bisect_left(range(len(data)), query.start_time, key=key)
    )
    right = (
        len(data)
        if query.end_time is None
        else bisect_right(range(len(data)), query.end_time, key=key)
    )
    columns = [TELEMETRY_COLUMNS.index(name) for name in query.columns]
    names = list(query.columns)
    instruments = None
    if query.instruments and (directory / "instruments.npy").is_file():
        instruments = np.load(
            directory / "instruments.npy", mmap_mode="r", allow_pickle=False
        )
        if instruments.shape != (len(data), len(INSTRUMENT_COLUMNS)):
            raise RuntimeError("Stored instruments do not match the flight.")
        names.extend(INSTRUMENT_COLUMNS)
    count = right - left
    if count <= query.max_points:
        indices = list(range(left, right))
    else:
        required = {left, right - 1}
        events = [summary.get("apogee_time_s")]
        events.extend(
            event["trigger_time_s"] for event in summary.get("parachute_events", [])
        )
        if query.instruments:
            events.extend(
                summary.get(name)
                for name in (
                    "rail_exit_time_s",
                    "burn_start_time_s",
                    "burn_end_time_s",
                    "max_q_time_s",
                    "max_speed_time_s",
                    "max_acceleration_time_s",
                )
            )
            events.extend(
                event.get("open_time_s")
                for event in summary.get("parachute_events", [])
            )
        for time in events:
            if time is not None and key(left) <= time <= key(right - 1):
                index = min(bisect_left(range(len(data)), time, key=key), right - 1)
                if index > left and abs(key(index - 1) - time) < abs(key(index) - time):
                    index -= 1
                required.add(index)
        signals = [data[:, column] for column in columns if column != 0]
        if not signals:
            signals = [data[:, 3]]
        if instruments is not None:
            signals.extend(instruments[:, i] for i in range(instruments.shape[1]))
        buckets = max(1, (query.max_points - len(required)) // (2 * len(signals)))
        # Min/max per bucket preserves envelopes; scans use bounded chunks.
        # Very large interactive histories can later add a disk-backed pyramid.
        boundaries = np.linspace(left, right, buckets + 1, dtype=int)
        for start, stop in zip(boundaries, boundaries[1:], strict=False):
            for signal in signals:
                low = high = int(start)
                for chunk_start in range(int(start), int(stop), 65_536):
                    chunk = signal[chunk_start : min(chunk_start + 65_536, stop)]
                    minimum = chunk_start + int(np.argmin(chunk))
                    maximum = chunk_start + int(np.argmax(chunk))
                    if signal[minimum] < signal[low]:
                        low = minimum
                    if signal[maximum] > signal[high]:
                        high = maximum
                # With every instrument enabled a 32-point query may not fit
                # every extremum. Reserve events first, then the raw channels.
                for index in (low, high):
                    if len(required) < query.max_points or not query.instruments:
                        required.add(index)
        # Several channels often share extrema. Spend the spare budget on time
        # coverage instead of letting long gaps accumulate during descent.
        spare = query.max_points - len(required)
        if spare < 0:
            raise ValueError("Increase max_points to preserve events and extrema.")
        for time in np.linspace(key(left), key(right - 1), spare + 2)[1:-1]:
            required.add(bisect_left(range(len(data)), time, left, right, key=key))
        indices = sorted(required)
    values = data[indices][:, columns]
    if instruments is not None:
        values = np.column_stack((values, instruments[indices]))
    return TelemetryResult.model_validate(
        {
            "columns": names,
            "data": values.tolist(),
            "total_rows": len(data),
            "matched_rows": count,
            "returned_rows": len(indices),
            "decimated": count > len(indices),
        }
    ).model_dump(mode="json")


def validate_csv_source(summary: dict, source: CsvSource) -> None:
    if source == "sensors" and not summary.get("sensor_samples"):
        raise ValueError("This run has no sensor recordings.")
    if source == "monte_carlo" and not summary.get("monte_carlo"):
        raise ValueError("This run has no Monte Carlo trials.")
    if source not in ("telemetry", "sensors", "monte_carlo"):
        raise ValueError("Unknown CSV source.")


def write_csv_stream(
    directory: Path, source: CsvSource, summary: dict, stream: TextIO
) -> None:
    if source == "sensors":
        if not summary.get("sensor_samples"):
            raise ValueError("This run has no sensor recordings.")
        with (directory / "sensors.csv").open(encoding="utf-8", newline="") as data:
            shutil.copyfileobj(data, stream)
    elif source == "monte_carlo":
        report = summary.get("monte_carlo")
        if not report:
            raise ValueError("This run has no Monte Carlo trials.")
        writer = csv.DictWriter(stream, fieldnames=list(MonteCarloTrial.model_fields))
        writer.writeheader()
        for trial in report["trials"]:
            row = MonteCarloTrial.model_validate(trial).model_dump()
            row["unopened_parachutes"] = " ".join(
                map(str, row.get("unopened_parachutes", []))
            )
            writer.writerow(row)
    elif source == "telemetry":
        data = np.load(directory / "telemetry.npy", mmap_mode="r", allow_pickle=False)
        if data.ndim != 2 or data.shape[1] != len(TELEMETRY_COLUMNS):
            raise RuntimeError("Stored telemetry has an invalid shape.")
        writer = csv.writer(stream)
        writer.writerow(TELEMETRY_COLUMNS)
        for start in range(0, len(data), 65_536):
            writer.writerows(data[start : start + 65_536])
    else:
        raise ValueError("Unknown CSV source.")


def export_csv_file(
    directory: Path,
    destination: Path,
    source: CsvSource,
    summary: dict,
    *,
    link_fn: Callable[[Path, Path], None] = os.link,
) -> Path:
    """Write CSV into a temporary file and atomically link it to destination."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=destination.parent,
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            write_csv_stream(directory, source, summary, stream)
            stream.flush()
            os.fsync(stream.fileno())
        # A hard link publishes atomically and refuses an existing destination,
        # including one created after the initial existence check.
        link_fn(temporary, destination)
        sync_directory(destination.parent)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
