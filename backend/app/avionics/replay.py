"""Offline control CSV and ESP32S3_FLIGHT_SINGLE SD v6 playback."""

import csv
import hashlib
import json
import math
import struct
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from .flight import WARMUP
from .link import PERIOD_US, RATE, connect_offline
from .probes import CHANNELS, exchange

# Same packed record as tools/convert_sd_log_v6.py in the flight checkout.
SD6 = struct.Struct("<IBBHIIIQ8B3f2f3f3f3f6f3h4I3I3BH4fI81s")
CRC_OFFSET = 171
SD_KEYS = (
    "baro_pressure_pa",
    "ax_g",
    "ay_g",
    "az_g",
    "gyro_raw_x_dps",
    "gyro_raw_y_dps",
    "gyro_raw_z_dps",
)
FIELDS = (
    "state",
    "event",
    "reason",
    "commands",
    "rejected",
    "sensor_status",
    "baro_samples",
    "height_m",
    "velocity_m_s",
    "ekf_height_m",
    "ekf_velocity_m_s",
)
MAX_TICKS = (2**32 - 1) // PERIOD_US


def sd_records(stream):
    """Reject a partial or corrupted record, including a discontinuous segment."""
    while raw := stream.read(SD6.size):
        if len(raw) != SD6.size:
            raise ValueError("Truncated SD v6 record.")
        data = SD6.unpack(raw)
        if data[0] != 0xA55A5AA5 or data[1] != 6 or data[3] != SD6.size:
            raise ValueError("Expected ESP32-S3 SD v6 record.")
        if zlib.crc32(raw[:CRC_OFFSET]) != data[54]:
            raise ValueError(f"Bad SD v6 CRC at sequence {data[4]}.")
        yield {
            "log_sequence": data[4],
            "flight_session_id": data[5],
            "esp_timer_us": data[7],
            "state": data[8],
            "latch_status": data[13],
            "loop_dt_us": data[39],
            "crc_ok": 1,
            "version": 6,
            **dict(zip(SD_KEYS, (data[50], *data[16:19], *data[21:24]), strict=True)),
        }


def sd_frames(records, stats):
    """Hold only the most recent available sensor values. Never read ahead."""
    previous = origin = last_seq = session = None
    tick = 0
    for row in records:
        if int(row["version"]) != 6 or int(row["crc_ok"]) != 1:
            raise ValueError("Unverified SD v6 CSV row.")
        stamp, seq = int(row["esp_timer_us"]), int(row["log_sequence"])
        if origin is None:
            origin = stamp
            session = int(row["flight_session_id"])
        if (
            session != int(row["flight_session_id"])
            or previous
            and (seq != last_seq + 1 or stamp <= previous[0])
        ):
            raise ValueError("Split sessions or discontinuous SD log. No gap filling.")
        sample = tuple(float(row[k]) for k in SD_KEYS)
        if not all(map(math.isfinite, sample)) or sample[0] <= 0:
            raise ValueError("Missing valid pressure or IMU data in SD log.")
        # v6 has no pin history. Reconstructed pins are for diagnostics only.
        latch, state = int(row["latch_status"]), int(row["state"])
        flags = int(state == 2 or bool(latch & 1)) | (latch & 2)
        if state > 11 or state < 0 or stamp < 0 or stamp - origin >= 2**32:
            raise ValueError("Invalid SD state or timestamp.")
        if previous:
            stats["largest_record_gap_us"] = max(
                stats["largest_record_gap_us"], stamp - previous[0]
            )
            while origin + tick * PERIOD_US < stamp:
                yield previous[1], previous[2], None
                tick += 1
        stats["records"] += 1
        stats["logged_dt_over_5ms"] += int(row["loop_dt_us"]) > PERIOD_US
        if origin + tick * PERIOD_US == stamp:
            yield flags, sample, None
            tick += 1
        previous = (stamp, flags, sample)
        last_seq = seq


def control_frames(reader, path):
    required = {"seq", "time_s", *CHANNELS, *FIELDS}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise ValueError("Expected bench sensor columns or converted SD v6 CSV.")
    armed = None
    if "flags" not in reader.fieldnames:
        scenario = json.loads(path.with_name("report.json").read_bytes())["scenario"]
        if scenario not in ("nominal", "unarmed"):
            raise ValueError("Missing original bench ARM state.")
        armed = int(scenario == "nominal")
    for seq, row in enumerate(reader):
        if int(row["seq"]) != seq or not math.isclose(
            float(row["time_s"]), (seq - WARMUP) / RATE, rel_tol=0, abs_tol=1e-7
        ):
            raise ValueError(f"Off-grid bench CSV at tick {seq}.")
        flags = (
            int(row["flags"]) if armed is None else armed | (2 if seq >= WARMUP else 0)
        )
        if not 0 <= flags <= 2047 or flags & 48 == 48:
            raise ValueError("Invalid virtual input flags.")
        yield flags, tuple(float(row[k]) for k in CHANNELS), row


def frames(path, stats):
    if path.suffix.lower() == ".bin":
        stats["format"] = "sd-v6-bin"
        with path.open("rb") as stream:
            yield from sd_frames(sd_records(stream), stats)
    else:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if "esp_timer_us" in (reader.fieldnames or ()):
                stats["format"] = "sd-v6-csv"
                yield from sd_frames(reader, stats)
            else:
                stats["format"] = "bench"
                yield from control_frames(reader, path)


def replay(folder, path, name, *, pair=None):
    stats = {"largest_record_gap_us": 0, "records": 0, "logged_dt_over_5ms": 0}
    rows = []
    different = 0
    with (
        TemporaryDirectory() as tmp,
        connect_offline(folder, Path(tmp) / "checkpoint", pair=pair) as bench,
    ):
        clock_us = 0
        for seq, (flags, sample, expected) in enumerate(frames(path, stats)):
            step_us = 25000 if flags & 512 else PERIOD_US
            clock_us += step_us
            if seq >= MAX_TICKS or clock_us >= 2**32:
                raise ValueError("Replay exceeds the virtual clock.")
            row = exchange(bench, seq, flags, sample)
            mismatch = []
            if expected:
                mismatch = [
                    k
                    for k in FIELDS
                    if not math.isclose(
                        row[k], float(expected[k]), abs_tol=1e-6, rel_tol=1e-6
                    )
                ]
                if mismatch:
                    different += 1
            row.update(
                time_s=(clock_us - PERIOD_US - (WARMUP * PERIOD_US if expected else 0))
                / 1e6,
                changed=" ".join(mismatch),
            )
            rows.append(row)
    if not rows:
        raise ValueError("Empty replay.")
    checks = {"input_valid": True}
    if stats["format"] == "bench":
        checks["matches_reference"] = different == 0
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "name": name,
        "kind": "replay",
        "checks": checks,
        "input": path.name,
        "sha256": digest,
        "sensor_reconstruction": stats["format"] != "bench",
        "stats": stats,
        "ticks": len(rows),
        "different_ticks": different if stats["format"] == "bench" else None,
        "commands": rows[-1]["commands"],
        "end_state": rows[-1]["state_name"],
    }, rows
