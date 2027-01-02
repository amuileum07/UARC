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
    STAGE_TRACK_COLUMNS,
    TELEMETRY_COLUMNS,
    TETHER_TRACK_COLUMNS,
    CsvSource,
    MonteCarloTrial,
    MultiStageTelemetry,
    SensorKind,
    TelemetryQuery,
    TelemetryResult,
)
from app.schemas.simulation import INSTRUMENT_COLUMNS
from app.storage_snapshots import publish_new, sync_directory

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


def _decimate_series(
    data: np.ndarray,
    pinned_times: list[float | None],
    max_points: int,
) -> np.ndarray:
    """Extrema- and event-preserving min/max bucket decimation on column 0 time."""
    total = len(data)
    if total <= max_points:
        return data
    required = {0, total - 1}

    def key(index: int) -> float:
        return float(data[index, 0])

    for time_val in pinned_times:
        if time_val is not None and key(0) <= time_val <= key(total - 1):
            idx = min(bisect_left(range(total), time_val, key=key), total - 1)
            if idx > 0 and abs(key(idx - 1) - time_val) < abs(key(idx) - time_val):
                idx -= 1
            required.add(idx)
    signals = [data[:, col] for col in range(1, data.shape[1])] or [data[:, 0]]
    for sig in signals:
        required.add(int(np.argmin(sig)))
        required.add(int(np.argmax(sig)))
    buckets = max(1, (max_points - len(required)) // (2 * len(signals)))
    boundaries = np.linspace(0, total, buckets + 1, dtype=int)
    for start, stop in zip(boundaries, boundaries[1:], strict=False):
        if stop <= start:
            continue
        for sig in signals:
            chunk = sig[int(start) : int(stop)]
            low = int(start) + int(np.argmin(chunk))
            high = int(start) + int(np.argmax(chunk))
            for idx in (low, high):
                if len(required) < max_points:
                    required.add(idx)
    spare = max_points - len(required)
    if spare > 0:
        for time_val in np.linspace(key(0), key(total - 1), spare + 2)[1:-1]:
            required.add(
                min(bisect_left(range(total), float(time_val), key=key), total - 1)
            )
    return data[sorted(required)]


def query_multistage_telemetry(
    directory: Path, summary: dict, max_points: int = 1500
) -> dict:
    """Return bounded stage trajectories and tether load curves with exact peaks."""
    if type(max_points) is not int or not 64 <= max_points <= 10_000:
        raise ValueError("max_points must be an integer between 64 and 10000.")
    manifest_path = directory / "multistage.json"
    if not manifest_path.is_file():
        return MultiStageTelemetry().model_dump(mode="json")
    import json

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    stage_meta = {s["stage_id"]: s for s in summary.get("stages", ())}
    tether_meta = {
        (t["lower_stage_id"], t["upper_stage_id"]): t
        for t in summary.get("tethers", ())
    }
    stages_out = []
    for entry in manifest.get("stages", ()):
        arr = np.load(directory / entry["file"], mmap_mode="r", allow_pickle=False)
        if arr.ndim != 2 or arr.shape[1] != len(STAGE_TRACK_COLUMNS):
            raise RuntimeError("Stored stage track has an invalid shape.")
        meta = stage_meta.get(entry["stage_id"], {})
        pinned = [
            meta.get("separation_time_s"),
            meta.get("ignition_time_s"),
            meta.get("burn_end_time_s"),
            meta.get("apogee_time_s"),
            meta.get("max_speed_time_s"),
            *(ev.get("trigger_time_s") for ev in meta.get("parachute_events", ())),
            *(ev.get("open_time_s") for ev in meta.get("parachute_events", ())),
        ]
        decimated = _decimate_series(np.asarray(arr, dtype=float), pinned, max_points)
        stages_out.append(
            {
                "stage_id": entry["stage_id"],
                "name": entry["name"],
                "order": entry["order"],
                "columns": list(STAGE_TRACK_COLUMNS),
                "data": decimated.tolist(),
            }
        )
    tethers_out = []
    for entry in manifest.get("tethers", ()):
        arr = np.load(directory / entry["file"], mmap_mode="r", allow_pickle=False)
        if arr.ndim != 2 or arr.shape[1] != len(TETHER_TRACK_COLUMNS):
            raise RuntimeError("Stored tether track has an invalid shape.")
        meta = tether_meta.get((entry["lower_stage_id"], entry["upper_stage_id"]), {})
        pinned = [
            meta.get("first_taut_time_s"),
            meta.get("max_tension_time_s"),
            meta.get("rupture_time_s"),
        ]
        decimated = _decimate_series(np.asarray(arr, dtype=float), pinned, max_points)
        tethers_out.append(
            {
                "lower_stage_id": entry["lower_stage_id"],
                "upper_stage_id": entry["upper_stage_id"],
                "name": entry["name"],
                "length_m": entry["length_m"],
                "columns": list(TETHER_TRACK_COLUMNS),
                "data": decimated.tolist(),
            }
        )
    return MultiStageTelemetry.model_validate(
        {"stages": stages_out, "tethers": tethers_out}
    ).model_dump(mode="json")


def validate_csv_source(summary: dict, source: CsvSource) -> None:
    if source == "sensors" and not summary.get("sensor_samples"):
        raise ValueError("This run has no sensor recordings.")
    if source == "monte_carlo" and not summary.get("monte_carlo"):
        raise ValueError("This run has no Monte Carlo trials.")
    if source == "tethers" and not summary.get("tethers"):
        raise ValueError("This run has no tether recordings.")
    if source == "stages" and not summary.get("stages"):
        raise ValueError("This run has no multi-stage recordings.")
    if source not in ("telemetry", "sensors", "monte_carlo", "tethers", "stages"):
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
        fields = [k for k in MonteCarloTrial.model_fields if k != "stage_impacts_m"]
        for stage in report.get("stages") or ():
            fields += [f"stage_{stage['order']}_impact_{axis}_m" for axis in "xy"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for trial in report["trials"]:
            row = MonteCarloTrial.model_validate(trial).model_dump()
            row["unopened_parachutes"] = " ".join(
                map(str, row.get("unopened_parachutes", []))
            )
            for name in ("separation_factors", "failed_separations"):
                row[name] = " ".join(map(str, row.get(name, [])))
            for order, point in enumerate(row.pop("stage_impacts_m", ()), 1):
                for axis, value in zip("xy", point or ("", ""), strict=True):
                    row[f"stage_{order}_impact_{axis}_m"] = value
            writer.writerow(row)
    elif source == "telemetry":
        data = np.load(directory / "telemetry.npy", mmap_mode="r", allow_pickle=False)
        if data.ndim != 2 or data.shape[1] != len(TELEMETRY_COLUMNS):
            raise RuntimeError("Stored telemetry has an invalid shape.")
        writer = csv.writer(stream)
        writer.writerow(TELEMETRY_COLUMNS)
        for start in range(0, len(data), 65_536):
            writer.writerows(data[start : start + 65_536])
    elif source == "tethers":
        if not summary.get("tethers") or not (directory / "multistage.json").is_file():
            raise ValueError("This run has no tether recordings.")
        import json

        manifest = json.loads((directory / "multistage.json").read_text("utf-8"))
        writer = csv.writer(stream)
        writer.writerow(
            ("tether_name", "lower_stage_id", "upper_stage_id", *TETHER_TRACK_COLUMNS)
        )
        for entry in manifest.get("tethers", ()):
            arr = np.load(directory / entry["file"], mmap_mode="r", allow_pickle=False)
            prefix = (
                entry["name"],
                entry["lower_stage_id"],
                entry["upper_stage_id"],
            )
            for row in arr:
                writer.writerow((*prefix, *row))
    elif source == "stages":
        if not summary.get("stages") or not (directory / "multistage.json").is_file():
            raise ValueError("This run has no multi-stage recordings.")
        import json

        manifest = json.loads((directory / "multistage.json").read_text("utf-8"))
        writer = csv.writer(stream)
        writer.writerow(("stage_order", "stage_id", "stage_name", *STAGE_TRACK_COLUMNS))
        for entry in manifest.get("stages", ()):
            arr = np.load(directory / entry["file"], mmap_mode="r", allow_pickle=False)
            prefix = (entry["order"], entry["stage_id"], entry["name"])
            for row in arr:
                writer.writerow((*prefix, *row))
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
        publish_new(temporary, destination, link_fn)
        sync_directory(destination.parent)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
