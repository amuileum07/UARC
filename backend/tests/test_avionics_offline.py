"""PC-only verification. No device lookup or operating system serial access."""

import csv
import io
import json
import os
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError

from app.avionics.assessment import Criteria, assess, fault_transform
from app.avionics.candidate import candidate_source
from app.avionics.comparison import p0_evidence, stats
from app.avionics.flight import WARMUP, ControlLoop
from app.avionics.link import (
    CRC,
    OFFLINE_REPLY,
    Bench,
    connect,
    connect_offline,
    decode,
)
from app.avionics.nodes import sensor_kinematics
from app.avionics.probes import (
    REST,
    Input,
    exchange,
    guarded_scenarios,
    run_probe,
    scenarios,
)
from app.avionics.replay import frames, replay, sd_frames, sd_records

CRITERIA = Criteria.model_validate_json(
    (
        Path(__file__).resolve().parents[2] / "examples" / "avionics-criteria.json"
    ).read_bytes()
)


def sd_frame(seq=0, micros=0, session=1):
    raw = bytearray(256)
    struct.pack_into(
        "<IBBHIIIQ", raw, 0, 0xA55A5AA5, 6, 1, 256, seq, session, micros // 1000, micros
    )
    struct.pack_into("<3f", raw, 36, 0.0, 0.0, 1.0)
    struct.pack_into("<3f", raw, 56, 1.5, 2.5, 3.5)
    struct.pack_into("<I", raw, 122, 5000)
    struct.pack_into("<f", raw, 155, 101325.0 + seq)
    struct.pack_into("<I", raw, 171, zlib.crc32(raw[:171]))
    return raw


def sd_stats():
    return {"records": 0, "largest_record_gap_us": 0, "logged_dt_over_5ms": 0}


class IsolationTests(unittest.TestCase):
    def test_old_and_extended_replies_are_not_interchangeable(self):
        data = OFFLINE_REPLY.pack(
            0x31525255,
            0,
            0,
            0,
            0,
            0,
            0,
            5,
            3,
            1,
            0,
            0,
            0,
            0,
            5000,
            0,
            0,
            0,
            1,
            0,
            0,
            0,
            0,
            0,
        )
        encoded = data + CRC.pack(zlib.crc32(data))
        self.assertEqual(decode(0, encoded, offline=True).loop_us, 5000)
        with self.assertRaises(RuntimeError):
            decode(0, encoded)
        damaged = bytearray(encoded)
        damaged[-5] ^= 1
        with self.assertRaisesRegex(RuntimeError, "CRC"):
            decode(0, damaged, offline=True)

    def test_offline_manifest_cannot_drive_usb(self):
        with TemporaryDirectory() as d, patch("app.avionics.link._usb") as usb:
            folder = Path(d)
            (folder / "bench.json").write_text('{"offline_protocol":1}')
            with self.assertRaisesRegex(ValueError, "Offline"), connect(folder, "COM1"):
                self.fail()
            usb.assert_not_called()
            with (
                self.assertRaisesRegex(ValueError, "manifest"),
                connect_offline(folder, folder / "nvs"),
            ):
                self.fail()

    def test_fault_injection_denied_for_ordinary_bench(self):
        b = Bench("id", lambda _: self.fail(), "native")
        loop = ControlLoop(b, False, True)
        loop.transform = fault_transform("imu_gap")
        with self.assertRaisesRegex(ValueError, "offline"):
            loop._exchange(REST, 0, 0)

    def test_unmatched_firmware_cannot_receive_candidate(self):
        with self.assertRaisesRegex(ValueError, "Review source"):
            candidate_source("src/deploy.cpp", "void unrelated() {}")
        self.assertEqual(candidate_source("unrelated.cpp", "ok"), "ok")

    def test_all_scripts_have_distinct_names(self):
        scripts = list(scenarios())
        self.assertGreaterEqual(len(scripts), 37)
        self.assertEqual(len(set(p.name for p in scripts)), len(scripts))


class SensorTests(unittest.TestCase):
    def test_fixed_attitude_has_zero_rotation_without_changing_flight(self):
        state = np.arange(13, dtype=float)
        derivative = list(range(13))
        sensed, rates = sensor_kinematics(state, derivative, fixed_attitude=True)
        np.testing.assert_array_equal(sensed[10:13], np.zeros(3))
        np.testing.assert_array_equal(state, np.arange(13))
        self.assertEqual(rates, derivative)
        unchanged, _ = sensor_kinematics(state, derivative, fixed_attitude=False)
        np.testing.assert_array_equal(unchanged, state)

    def test_burnout_uses_past_velocity_only(self):
        state = np.arange(13, dtype=float)
        derivative = [0] * 13
        derivative[5] = -667
        _, rates = sensor_kinematics(
            state, derivative, fixed_attitude=False, interval=(0.005, (3.0, 4.0, 5.05))
        )
        self.assertAlmostEqual(rates[5], -10)
        self.assertEqual(derivative[5], -667)
        with self.assertRaises(ValueError):
            sensor_kinematics(
                state, derivative, fixed_attitude=False, interval=(0, (3, 4, 5))
            )

    def test_window_and_recovery(self):
        transform = fault_transform("combined_gap")
        for tick in (299, 300, 399, 400):
            flags, _ = transform(tick + WARMUP, 3, REST)
            self.assertEqual(flags, 15 if 300 <= tick < 400 else 3)
        transform = fault_transform("baro_frozen")
        transform(300 + WARMUP, 3, REST)
        new = (95000, 1, 0, 0, 0, 0, 0)
        self.assertEqual(transform(301 + WARMUP, 3, new)[1], (REST[0], *new[1:]))
        self.assertEqual(transform(400 + WARMUP, 3, new)[1], new)
        self.assertEqual(
            fault_transform("imu_gap")(WARMUP + 302, 3, REST)[0], 3 | Input.NO_IMU
        )

    def test_lag_history_not_shared(self):
        delayed = fault_transform("sensor_lag")
        for t in range(21):
            _, data = delayed(t + WARMUP, 3, (t, *REST[1:]))
        self.assertEqual(data[0], 0)
        self.assertEqual(fault_transform("sensor_lag")(WARMUP, 3, REST)[1], REST)


class ReplayTests(unittest.TestCase):
    def test_binary_layout_and_causal_sample_hold(self):
        data = sd_frame() + sd_frame(1, 12000) + sd_frame(2, 20000)
        stats = sd_stats()
        result = list(sd_frames(sd_records(io.BytesIO(data)), stats))
        self.assertEqual(
            [sample[0] for _, sample, _ in result], [101325] * 3 + [101326, 101327]
        )
        self.assertEqual(result[0][1][1:], (0, 0, 1, 1.5, 2.5, 3.5))
        self.assertEqual(
            stats,
            {"records": 3, "logged_dt_over_5ms": 0, "largest_record_gap_us": 12000},
        )

    def test_corruption_truncation_session_and_clock_rejected(self):
        bad = sd_frame()
        bad[100] = 255
        for stream in (
            bad,
            sd_frame()[:120],
            sd_frame() + sd_frame(1, 5000, 2),
            sd_frame() + sd_frame(2, 5000),
            sd_frame() + sd_frame(1, 0),
        ):
            with self.subTest(length=len(stream)), self.assertRaises(ValueError):
                list(sd_frames(sd_records(io.BytesIO(stream)), sd_stats()))

    def test_control_grid_and_missing_inputs_rejected(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "test.csv"
            for data in (
                "seq,flags\n0,0\n",
                "seq,time_s,flags,pressure_pa,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps\n1,-2,1,101325,0,0,1,0,0,0\n",
            ):
                path.write_text(data)
                with self.assertRaises(ValueError):
                    list(frames(path, sd_stats()))

    def test_converted_sd_csv_and_crc_flag(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "test.csv"
            row = next(sd_records(io.BytesIO(sd_frame())))
            for flag in (1, 0):
                with path.open("w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=row)
                    writer.writeheader()
                    writer.writerow(dict(row, crc_ok=flag))
                if flag:
                    self.assertEqual(len(list(frames(path, sd_stats()))), 1)
                else:
                    with self.assertRaises(ValueError):
                        list(frames(path, sd_stats()))


def fixture():
    rows = []
    for i in range(WARMUP + 450):
        command = int(i >= WARMUP + 400)
        rows.append(
            dict(
                seq=i,
                time_s=(i - WARMUP) / 200,
                commands=command,
                rejected=0,
                flags=1 if i < WARMUP else 3,
                latch=15 if command else 3 if i >= WARMUP else 1,
                watchdog_ok=1,
                nvs_errors=0,
                loop_us=5000,
                sensor_status=5,
                state_name="DEPLOYED" if command else "ARMED",
                reason_name="launch_timer",
                vz_m_s=-1,
                height_agl_m=100,
            )
        )
    result = {
        "scenario": "nominal",
        "timing": {"deadline_misses": None},
        "states": [
            {"state": k} for k in ("PREARM", "ARMED", "LAUNCHED", "BOOST", "DEPLOYED")
        ],
        "checks": dict.fromkeys(
            [
                "one_release_or_inhibited",
                "virtual_interlock",
                "no_early_command",
                "feedback_applied",
                "complete_flight",
            ],
            True,
        ),
        "diagnostics": {"ekf_height_rmse_m": 0, "ekf_velocity_rmse_m_s": 0},
        "flight": {"landed": True},
        "commands": 1,
        "rejected_requests": 0,
        "command_minus_apogee_s": 0.05,
    }
    return result, rows


class AcceptanceTests(unittest.TestCase):
    def test_p0_counts_do_not_reward_silence_or_missed_trials(self):
        trials = [
            {
                "name": f"trial_{i}",
                "kind": "monte_carlo",
                "commands": count,
                "offset_s": dt,
                "checks": {
                    "single_acceptance": count <= 1,
                    "apogee_window": dt is not None and 0 <= dt <= 0.25,
                },
            }
            for i, (count, dt) in enumerate(((0, None), (1, -0.1), (2, 0.1), (1, 0.1)))
        ]
        evidence = p0_evidence(trials)
        self.assertEqual(
            evidence["timing"]["monte_carlo"],
            {
                "total": 4,
                "missing_or_repeated": 2,
                "before_peak": 1,
                "within_window": 1,
            },
        )
        self.assertFalse(any(evidence["resets"].values()))

    def test_simulator_impact_does_not_imply_landed(self):
        result, rows = fixture()
        observed = assess(result, rows, CRITERIA)
        self.assertFalse(observed["checks"]["firmware_landed"])
        self.assertTrue(observed["simulator_landed"])
        self.assertTrue(
            all(
                assess(
                    result,
                    rows,
                    CRITERIA.model_copy(update={"require_firmware_landing": False}),
                )["checks"].values()
            )
        )

    def test_prelaunch_command_and_invalid_window(self):
        result, rows = fixture()
        rows[105]["commands"] = 1
        result["command_minus_apogee_s"] = -0.2
        checks = assess(result, rows, CRITERIA)["checks"]
        for field in (
            "apogee_window",
            "prelaunch_inhibit",
            "single_acceptance",
            "interlock_at_acceptance",
        ):
            self.assertFalse(checks[field])
        with self.assertRaises(ValidationError):
            Criteria(**{**CRITERIA.model_dump(), "earliest_offset_s": 1.0})

    def test_preexisting_fault_not_credited_for_detection(self):
        result, rows = fixture()
        for row in rows[WARMUP + 290 : WARMUP + 400]:
            row["sensor_status"] = 4
        checks = assess(result, rows, CRITERIA, fault="imu_gap")["checks"]
        self.assertFalse(checks["imu_detected"])
        self.assertTrue(checks["imu_recovered"])

    def test_guarded_expectations_extend_the_original_suite(self):
        original = {case.name: case for case in scenarios()}
        guarded = {case.name: case for case in guarded_scenarios()}
        self.assertLess(set(original), set(guarded))
        changed = {k for k, case in original.items() if guarded[k] != case}
        self.assertEqual(
            changed,
            {
                "pwm_safe",
                "pwm_prelaunch",
                "pwm_repeat",
                "pwm_and_timer",
                "record_active_corrupt",
                "reset_lost_write",
            },
        )

    def test_guarded_firmware_must_not_release_early_without_sensors(self):
        result, rows = fixture()
        result["command_minus_apogee_s"] = -1.1
        plain = assess(result, rows, CRITERIA, fault="combined_gap")["checks"]
        self.assertNotIn("apogee_window", plain)
        guarded = assess(result, rows, CRITERIA, fault="combined_gap", guards=True)
        self.assertFalse(guarded["checks"]["apogee_window"])

    def test_permanent_faults_do_not_recover(self):
        lost = fault_transform("combined_loss")
        for tick in (300, 5000):
            flags, _ = lost(WARMUP + tick, 0, REST)
            self.assertTrue(flags & Input.NO_IMU and flags & Input.NO_BARO)
        climb = fault_transform("baro_false_climb")
        pressures = [
            climb(WARMUP + tick, 0, REST)[1][0] for tick in (299, 300, 301, 900)
        ]
        self.assertEqual(pressures[0], pressures[1])
        self.assertGreater(pressures[1], pressures[2])
        self.assertGreater(pressures[2], pressures[3])

    def test_failure_not_dropped_from_monte_carlo(self):
        group = stats(
            [
                {"checks": {"ok": True}, "passed": True, "offset_s": 0.25},
                {"checks": {"ok": False}, "passed": False},
            ]
        )
        self.assertEqual(
            (group["total"], group["passed"], group["offset_s"]["count"]), (2, 1, 1)
        )


@unittest.skipUnless(
    os.getenv("UARC_OFFLINE_ORIGINAL") and os.getenv("UARC_OFFLINE_CANDIDATE"),
    "requires matched external offline builds",
)
class NativeChecks(unittest.TestCase):
    def test_known_regressions_and_candidate(self):
        for key in ("ORIGINAL", "CANDIDATE"):
            folder = Path(os.environ["UARC_OFFLINE_" + key])
            candidate = key == "CANDIDATE"
            manifest = json.loads((folder / "bench.json").read_bytes())
            self.assertEqual(manifest["config_isolation"]["output_on"], candidate)
            for case in scenarios():
                if case.name not in (
                    "pwm_safe",
                    "wire_glitch",
                    "reset_after_command",
                    "reset_lost_write",
                    "record_active_corrupt",
                    "imu_freshness",
                    "watchdog_web",
                    "rest_z",
                    "low_force",
                ):
                    continue
                with self.subTest(key=key, name=case.name):
                    rec, _ = run_probe(folder, case)
                    self.assertEqual(all(rec["checks"].values()), candidate, rec)

    def test_candidate_does_not_accept_before_descent_or_during_short_gap(self):
        # Only synthesized sensor values reach C++. Move the pressure peak
        # well beyond the normal timer, including a brief outage at expiry.
        folder = Path(os.environ["UARC_OFFLINE_CANDIDATE"])
        for peak, gap in ((2.85, False), (4.65, False), (4.65, True)):
            with (
                self.subTest(peak=peak, gap=gap),
                TemporaryDirectory() as tmp,
                connect_offline(folder, Path(tmp) / "nvs") as bench,
            ):
                accepted = []
                commands = 0
                for i in range(WARMUP + 1100):
                    t = (i - WARMUP) / 200
                    height = 4.9 * max(t, 0) * (2 * peak - t)
                    flags = 1 if t < 0 else 3
                    if gap and 3.955 <= t < 4.055:
                        flags |= Input.NO_BARO
                    row = exchange(
                        bench, i, flags, (101325 - 12 * height, 0, 0, 1, 0, 0, 0)
                    )
                    if row["commands"] > commands:
                        accepted.append(t)
                        commands = row["commands"]
                self.assertEqual(commands, 1)
                self.assertGreaterEqual(accepted[0], peak)
                self.assertLessEqual(accepted[0] - peak, CRITERIA.latest_offset_s)

    def test_receiver_rejects_unavailable_or_uncertain_record(self):
        folder = Path(os.environ["UARC_OFFLINE_CANDIDATE"])
        with TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "nvs"
            with connect_offline(folder, checkpoint) as bench:
                for i in range(1250):
                    flags = 1 if i < WARMUP else 3 | Input.RECEIVER_FAIL
                    result = exchange(bench, i, flags, REST)
                self.assertEqual(result["commands"], 0)
                self.assertGreater(result["rejected"], 0)
                self.assertNotEqual(result["state_name"], "DEPLOYED")
            # Simulate a torn receipt as well as damage to the primary record.
            Path(str(checkpoint) + ".accepted").write_bytes(b"partial")
            checkpoint.write_bytes(b"partial")
            with connect_offline(folder, checkpoint) as bench:
                for i in range(300):
                    result = exchange(bench, i, 3, REST)
                self.assertEqual(result["commands"], 0)
                self.assertGreater(result["rejected"], 0)
                self.assertNotEqual(result["state_name"], "DEPLOYED")

    def test_repeated_boot_and_independent_test_sessions(self):
        folder = Path(os.environ["UARC_OFFLINE_CANDIDATE"])
        for _ in range(2):
            with TemporaryDirectory() as tmp:
                checkpoint = Path(tmp) / "nvs"
                with connect_offline(folder, checkpoint) as bench:
                    for i in range(1250):
                        row = exchange(bench, i, 1 if i < WARMUP else 3, REST)
                    self.assertEqual(row["commands"], 1)
                for _ in range(2):
                    checkpoint.write_bytes(b"torn")
                    with connect_offline(folder, checkpoint) as bench:
                        for i in range(930):
                            row = exchange(bench, i, 3, REST)
                        self.assertEqual(row["commands"], 0)
                        self.assertEqual(row["state_name"], "DEPLOYED")

    def test_freeze_requires_history_and_clears_on_fresh_samples(self):
        folder = Path(os.environ["UARC_OFFLINE_CANDIDATE"])
        for bit in (1, 4):
            with (
                self.subTest(bit=bit),
                TemporaryDirectory() as tmp,
                connect_offline(folder, Path(tmp) / "nvs") as bench,
            ):
                for i in range(710):
                    # After a short moving interval, freeze just one instrument.
                    pressure_time = min(i, 549) if bit == 4 and i < 665 else i
                    gyro_time = min(i, 549) if bit == 1 and i < 665 else i
                    sample = (
                        REST
                        if i < WARMUP
                        else (
                            101325 - (pressure_time - WARMUP) * 0.5,
                            0,
                            0,
                            1,
                            gyro_time * 0.01,
                            0,
                            0,
                        )
                    )
                    row = exchange(bench, i, 1 if i < WARMUP else 3, sample)
                    if i in (399, 565, 709):
                        self.assertEqual(row["sensor_status"] & 5, 5)
                    if i in (615, 660):
                        self.assertEqual(row["sensor_status"] & 5, 5 ^ bit)
                self.assertEqual(row["commands"], 0)

    def test_sd_binary_to_controller(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "flight.BIN"
            source.write_bytes(b"".join(sd_frame(i, 5000 * i) for i in range(30)))
            rec, rows = replay(
                Path(os.environ["UARC_OFFLINE_ORIGINAL"]), source, "test"
            )
            self.assertTrue(rec["sensor_reconstruction"])
            self.assertEqual(len(rows), 30)
            self.assertEqual(rec["end_state"], "SAFE")
