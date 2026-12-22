"""Closed-loop adapter, time budget and transport tests, without real GPIO."""

import json
import os
import unittest
import zlib
from configparser import ConfigParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from test_design import EXAMPLE, compile_payload, design_payload

from app.avionics.boards import BOARDS, USB_PROTOCOL
from app.avionics.flight import (
    WARMUP,
    ControlLoop,
    check_input,
    specific_force,
    verify_flight,
)
from app.avionics.link import CRC, REPLY, REQUEST, Bench, _usb, connect, decode, request
from app.avionics.report import render_report
from app.schemas import SensorSuite


def scenario():
    config, _ = compile_payload(design_payload())
    config.flight.sensors = SensorSuite.model_validate_json(
        EXAMPLE.with_name("avionics-sensors.json").read_bytes()
    )
    return config


def stub(data: bytes) -> bytes:
    magic, seq, flags, *_ = REQUEST.unpack_from(data)
    if magic != 0x31435255 or zlib.crc32(data[:-4]) != CRC.unpack(data[-4:])[0]:
        raise ValueError("Bad test input.")
    # Deliberately late command to distinguish this from an apogee trigger.
    command = int(flags == 3 and seq >= WARMUP + 890)
    state = 8 if command else (3 if flags == 1 else 4 if flags == 3 else 0)
    payload = REPLY.pack(
        0x31525255,
        seq,
        state,
        0,
        command,
        command,
        0,
        5,
        (seq + 1) // 4,
        10,
        0,
        0,
        0,
        0,
    )
    return payload + CRC.pack(zlib.crc32(payload))


class TransportTests(unittest.TestCase):
    def test_packet_checks_crc_sequence_and_finite_values(self):
        sample = (100000, 0, 0, 1, 0, 0, 0)
        payload = request(733, 3, sample)
        self.assertEqual(len(payload), 44)
        valid = stub(payload)
        self.assertEqual(len(valid), 60)
        self.assertEqual(decode(733, valid).state, 4)
        for seq, damaged in [(0, valid), (733, valid[:-1]), (733, b"\0" + valid[1:])]:
            with self.subTest(seq=seq), self.assertRaises(RuntimeError):
                decode(seq, damaged)
        with self.assertRaises(ValueError):
            request(0, 0, (float("nan"), *sample[1:]))

    def test_usb_rejects_wrong_identity_without_writing(self):
        with (
            patch("serial.Serial") as serial,
            patch("app.avionics.link.time.monotonic", side_effect=[0, 1, 5]),
        ):
            port = serial.return_value.__enter__.return_value
            port.read_until.return_value = b"Unrelated device\n"
            with self.assertRaises(RuntimeError), _usb("dummy", b"expected\n"):
                self.fail("Unidentified device accepted.")
            port.write.assert_not_called()

    def test_usb_allows_only_identified_frames(self):
        with patch("serial.Serial") as serial:
            port = serial.return_value.__enter__.return_value
            port.read_until.return_value = b"known\n"
            data = request(0, 0, (100000, 0, 0, 1, 0, 0, 0))
            port.write.return_value = len(data)
            port.read.return_value = stub(data)
            with _usb("dummy", b"known\n") as exchange:
                self.assertEqual(decode(0, exchange(data)).commands, 0)
            port.write.assert_called_once_with(data)
            port.read.assert_called_once_with(60)

    def test_usb_does_not_mistake_repeated_identity_for_a_reply(self):
        with patch("serial.Serial") as serial:
            port = serial.return_value.__enter__.return_value
            hello = b"UARC-BENCH/1 5000 " + b"a" * 64 + b"\n"
            port.read_until.return_value = hello
            frames = [request(i, 0, (100000, 0, 0, 1, 0, 0, 0)) for i in range(2)]
            port.write.return_value = len(frames[0])
            port.read.side_effect = [hello[:60], hello[60:], *map(stub, frames)]
            with _usb("dummy", hello) as exchange:
                for i, data in enumerate(frames):
                    self.assertEqual(decode(i, exchange(data)).commands, 0)
            self.assertEqual(port.reset_input_buffer.call_count, 2)
            # Partial trailing hello fragment after input reset still recovers tick 0.
            tail = hello[-10:]
            first_reply = stub(frames[0])
            port.read.side_effect = [
                tail + first_reply[:-10],
                first_reply[-10:],
                stub(frames[1]),
            ]
            with _usb("dummy", hello) as exchange:
                for i, data in enumerate(frames):
                    self.assertEqual(decode(i, exchange(data)).commands, 0)

    def test_accelerometer_specific_force(self):
        for accel, expected in [((0, 0, 0), 1), ((0, 0, -9.80665), 0)]:
            np.testing.assert_allclose(
                specific_force(accel, (1, 0, 0, 0), 9.80665), (0, 0, expected)
            )
        np.testing.assert_allclose(
            specific_force((0, 0, 0), (0, 1, 0, 0), 9.80665), (0, 0, -1)
        )

    def test_driver_limits_each_axis_and_keeps_unclipped_extrema(self):
        def capture(frame):
            self.assertEqual(
                REQUEST.unpack_from(frame)[3:], (100000, -16, 1, 16, 2000, -2000, 2)
            )
            return stub(frame)

        loop = ControlLoop(Bench("test", capture, "native"), False, False)
        loop._exchange((100000, -17, 1, 80, 3000, -2001, 2), 0, 0)
        self.assertEqual(loop.rows[0]["raw_accel_peak_g"], 80)
        self.assertEqual(loop.rows[0]["raw_gyro_peak_dps"], 3000)
        with self.assertRaises(ValueError):
            loop._exchange((100000, 0, 0, float("inf"), 0, 0, 0), 0, 0)

    def test_timing_includes_late_start(self):
        loop = ControlLoop(Bench("test", stub, "native"), True, False)
        loop.epoch = 0
        with patch(
            "app.avionics.flight.time.perf_counter_ns",
            side_effect=[5400000, 5400000, 5400000, 5500000],
        ):
            loop._exchange((100000, 0, 0, 1, 0, 0, 0), 0, 0)
        self.assertEqual(loop.rows[0]["round_trip_us"], 100)
        self.assertEqual(loop.rows[0]["response_us"], 5500)


class BoardTests(unittest.TestCase):
    source_id = "a" * 64

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.manifest = self.folder / "bench.json"
        self.settings = {
            "source_id": self.source_id,
            "period_us": 5000,
            "usb_protocol": USB_PROTOCOL,
        }
        self.manifest.write_text(json.dumps(self.settings), encoding="utf-8")

    def test_platformio_targets_and_wire_identities_agree(self):
        config = ConfigParser(interpolation=None)
        config.read(
            Path(__file__).resolve().parents[1] / "bench/esp32s3/platformio.ini"
        )
        self.assertEqual(
            {f"env:{b.environment}" for b in BOARDS.values()},
            {section for section in config if section.startswith("env:")},
        )
        for profile in BOARDS.values():
            board_id = config[f"env:{profile.environment}"]["board"]
            self.assertEqual(
                profile.hello(self.source_id),
                f"UARC-BENCH/2 {board_id} 5000 {self.source_id}\n".encode(),
            )
            self.assertLess(len(profile.hello(self.source_id)), 128)

    def test_identified_usb_endpoints(self):
        for key, profile in BOARDS.items():
            with self.subTest(board=key), patch("serial.Serial") as serial:
                port = serial.return_value.__enter__.return_value
                port.read_until.return_value = profile.hello(self.source_id)
                data = request(0, 0, (100000, 0, 0, 1, 0, 0, 0))
                port.write.return_value = len(data)
                port.read.return_value = stub(data)
                with connect(self.folder, "dummy", board=key) as bench:
                    self.assertEqual(bench.target, f"{key}-usb")
                    self.assertEqual(decode(0, bench.exchange(data)).commands, 0)
                self.assertEqual(port.dtr, key != "esp32s3")
                port.write.assert_called_once_with(data)

    def test_wrong_usb_board_source_and_version_are_rejected_before_output(self):
        for hello in (
            BOARDS["teensy40"].hello(self.source_id),
            BOARDS["teensy41"].hello("b" * 64),
            f"UARC-BENCH/1 5000 {self.source_id}\n".encode(),
        ):
            with self.subTest(hello=hello), patch("serial.Serial") as serial:
                port = serial.return_value.__enter__.return_value
                port.read_until.return_value = hello
                with (
                    self.assertRaisesRegex(RuntimeError, "mismatch"),
                    connect(self.folder, "dummy", board="teensy41"),
                ):
                    self.fail("Unexpected USB identity accepted")
                port.write.assert_not_called()

    def test_legacy_usb_is_limited_to_the_original_esp32s3(self):
        del self.settings["usb_protocol"]
        self.manifest.write_text(json.dumps(self.settings), encoding="utf-8")
        with patch("serial.Serial") as serial:
            for board, device in (
                ("teensy41", "dummy"),
                ("unsupported", "dummy"),
                ("pico", None),
            ):
                with (
                    self.assertRaises(ValueError),
                    connect(self.folder, device, board=board),
                ):
                    self.fail("Invalid target selection accepted")
            serial.assert_not_called()
            port = serial.return_value.__enter__.return_value
            port.read_until.return_value = (
                f"UARC-BENCH/1 5000 {self.source_id}\n".encode()
            )
            with connect(self.folder, "dummy") as bench:
                self.assertEqual(bench.target, "esp32s3-usb")


class FlightTests(unittest.TestCase):
    def test_unsupported_inputs_fail_before_launch(self):
        config = scenario()
        config.flight.terminate_on_apogee = True
        with self.assertRaisesRegex(ValueError, "descent"):
            check_input(config)
        config.flight.terminate_on_apogee = False
        config.flight.sensors.accelerometer = None
        with self.assertRaisesRegex(ValueError, "accelerometer"):
            check_input(config)
        config.rocket.parachutes.clear()
        with self.assertRaisesRegex(ValueError, "exactly one"):
            check_input(config)

    def test_decision_is_causal_and_every_virtual_tick_is_delivered(self):
        config = scenario()
        before = config.model_dump_json()
        loop = ControlLoop(Bench("test", stub, "native"), False, True)
        with np.errstate(divide="raise", invalid="raise"):
            result = verify_flight(config, loop)
        self.assertEqual(before, config.model_dump_json())
        self.assertTrue(result["passed"], result)
        self.assertIsNone(result["timing"]["deadline_misses"])
        self.assertAlmostEqual(result["command_time_s"], 4.45)
        self.assertGreater(result["command_minus_apogee_s"], 0.2)
        self.assertAlmostEqual(
            result["flight"]["parachute_events"][0]["trigger_time_s"], 4.45
        )
        np.testing.assert_allclose(np.diff([r["time_s"] for r in loop.rows]), 0.005)
        json.dumps(result, allow_nan=False)
        result["flight"]["name"] = "<script>alert()</script>"
        self.assertNotIn("<script>", render_report(result, loop.rows))
        for key, profile in BOARDS.items():
            result["target"] = f"{key}-usb"
            self.assertIn(profile.label, render_report(result, loop.rows))

    @unittest.skipUnless(
        os.getenv("UARC_BENCH_DIR"), "Requires local flight computer build"
    )
    def test_original_controller_and_inhibit(self):
        for armed in (True, False):
            with (
                self.subTest(armed=armed),
                connect(Path(os.environ["UARC_BENCH_DIR"])) as bench,
            ):
                loop = ControlLoop(bench, False, armed)
                result = verify_flight(scenario(), loop)
                self.assertEqual(result["commands"], int(armed))
                self.assertTrue(result["checks"]["feedback_applied"])
                self.assertEqual(
                    result["command_reason"], "launch_timer" if armed else "none"
                )
                self.assertEqual(result["command_time_s"], 4.0 if armed else None)
                self.assertEqual(len(result["flight"]["parachute_events"]), int(armed))
                self.assertTrue(result["checks"]["complete_flight"])


if __name__ == "__main__":
    unittest.main()
