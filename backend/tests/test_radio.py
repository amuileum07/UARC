"""Protocol, scheduler and serial edge cases. No physical ports are used."""

import json
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from app.radio.__main__ import main
from app.radio.codec import (
    NAMES,
    Decoder,
    Received,
    Status,
    Telemetry,
    api_frame,
    destination,
    transmit,
    uart_payload,
)
from app.radio.report import save
from app.radio.session import Sender, airtime_ms, receive, samples, simulate
from app.radio.transport import open_radio, send_one
from app.schemas.radio import RADIO_SETTINGS, LoRaSPI, LoRaUART, XBee

PACKET = Telemetry(1, 100, 4, 0, 0, 37, 100000.0, 24.0, -1.0)
RADIOS = Path(__file__).resolve().parents[2] / "examples" / "radio"
IEEE = XBee(kind="xbee3-802154", period_ms=100)
ZIGBEE = XBee(kind="xbee3-zigbee", api=2)
SX = LoRaSPI(kind="lora-sx1262")
UART = LoRaUART(kind="lora-uart")
REYAX = LoRaUART(kind="lora-rylr998")
ADDRESS = bytes.fromhex("0013a20012345678")


class CodecTests(unittest.TestCase):
    def test_wire_contract_and_corruption(self):
        wire = bytes.fromhex(
            "555201140100000064000000040000250050c3470000c041000080bf8180054b"
        )
        self.assertEqual(PACKET.encode(), wire)
        self.assertEqual(Telemetry.decode(wire), PACKET)
        for data in (wire[:-1], wire + b"\0", wire[:9] + b"\xff" + wire[10:]):
            with self.assertRaises(ValueError):
                Telemetry.decode(data)
        with self.assertRaises(ValueError):
            replace(PACKET, height_m=float("nan"))

    def test_digi_txdata_frame_and_unicast_fields(self):
        # Digi XBee 3 802.15.4 guide, 0x10 unicast example, plus the API envelope.
        vector = bytes.fromhex("7e001410520013a20012345678fffe000054784461746191")
        self.assertEqual(
            api_frame(b"\x10\x52" + ADDRESS + b"\xff\xfe\0\0TxData", 1), vector
        )
        frame = transmit(IEEE, PACKET, ADDRESS)
        self.assertEqual(frame[3:17], b"\x10\x02" + ADDRESS + b"\xff\xfe\0\0")
        self.assertEqual(frame[17:-1], PACKET.encode())
        self.assertEqual(sum(frame[3:]) & 255, 255)
        self.assertEqual(
            transmit(IEEE, PACKET, destination(IEEE, "12AF"))[3:8],
            b"\x01\x02\x12\xaf\0",
        )
        for config, address in [
            (IEEE, "FFFF"),
            (IEEE, "000000000000FFFF"),
            (ZIGBEE, "12AF"),
            (ZIGBEE, None),
            (REYAX, "0"),
            (UART, "1"),
        ]:
            with self.assertRaises(ValueError):
                destination(config, address)

    def test_xbee_escaped_stream_and_status_matching(self):
        address = bytes.fromhex("7e7d111300112233")
        frame = api_frame(b"\x90" + address + b"\xff\xfe\0" + PACKET.encode(), 2)
        self.assertIn(b"\x7d\x5e\x7d\x5d\x7d\x31\x7d\x33", frame)
        decoder = Decoder(ZIGBEE)
        bad = frame[:-1] + bytes([frame[-1] ^ 1])
        result = []
        for byte in bad + frame + api_frame(b"\x8b\x02\xff\xfe\0\0\0", 2):
            result.extend(decoder.feed(bytes([byte])))
        self.assertEqual(
            result, [Received(PACKET, address.hex().upper()), Status(2, 0)]
        )
        self.assertEqual(decoder.errors, 1)
        # Truncated API=2 frame followed by a new start delimiter and malformed status.
        self.assertEqual(
            decoder.feed(frame[:5] + frame), [Received(PACKET, address.hex().upper())]
        )
        self.assertEqual(decoder.feed(api_frame(b"\x8b\x01\x02", 2)), [])
        self.assertEqual(decoder.errors, 3)

    def test_legacy_reception_is_specific_to_802154(self):
        data = b"\x81\x12\x34\x45\x00" + PACKET.encode()
        frame = api_frame(data, 1)
        decoder = Decoder(IEEE)
        self.assertEqual(decoder.feed(frame), [Received(PACKET, "1234", -69)])
        self.assertEqual(Decoder(ZIGBEE).feed(api_frame(data, 2)), [])
        self.assertEqual(decoder.feed(api_frame(b"\x89\x02\x01", 1)), [Status(2, 1)])
        self.assertEqual(
            decoder.feed(
                api_frame(b"\x90" + b"\xff" * 8 + b"\x12\x34\0" + PACKET.encode(), 1)
            ),
            [Received(PACKET, "1234")],
        )

    def test_rylr998_and_uart_fragmentation(self):
        line = uart_payload(PACKET.encode())
        self.assertEqual(len(line), 48)
        self.assertEqual(
            transmit(REYAX, PACKET, b"50"), b"AT+SEND=50,48," + line + b"\r\n"
        )
        decoder = Decoder(REYAX)
        self.assertEqual(decoder.feed(b"+RCV=7, 48, " + line[:4]), [])
        self.assertEqual(
            decoder.feed(line[4:] + b", -98, 8.5\r\n+ERR=17\r\n+OK\r\n"),
            [Received(PACKET, "7", -98, 8.5), Status(0, 17), Status(0, 0)],
        )
        self.assertEqual(
            decoder.feed(b"+ERR=--5\r\n"),
            [Status(0, -1)],
        )
        self.assertEqual(decoder.feed(b"+RCV=7,49," + line + b",-98,2\r\n"), [])
        self.assertEqual(decoder.errors, 1)
        decoder = Decoder(UART)
        self.assertEqual(
            decoder.feed(b"X" * 300 + b"\n" + line + b"\r\n"), [Received(PACKET)]
        )
        self.assertEqual(decoder.errors, 1)

    def test_invalid_settings_and_port_injection(self):
        for settings in (
            {"kind": "lora-uart", "port": "COM7"},
            {"kind": "lora-sx1276", "tcxo_v": 1.8},
            {"kind": "lora-sx1262", "spreading_factor": 15},
            {"kind": "xbee3-802154", "api": 3},
            {"kind": "xbee3-zigbee", "period_ms": 21},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                RADIO_SETTINGS.validate_python(settings)


class SessionTests(unittest.TestCase):
    def test_all_examples_round_trip_and_save_reports_offline(self):
        self.assertEqual(set(NAMES), {p.stem for p in RADIOS.glob("*.json")})
        for name in NAMES:
            with (
                self.subTest(name=name),
                TemporaryDirectory() as d,
                patch("serial.Serial") as serial,
            ):
                cfg = RADIO_SETTINGS.validate_json(
                    (RADIOS / f"{name}.json").read_bytes()
                )
                trace = [
                    replace(PACKET, seq=i, time_ms=i * cfg.period_ms) for i in range(50)
                ]
                run = simulate(cfg, trace)
                result = save(run, Path(d))
                self.assertEqual(result["counts"], {"simulated_rx": 50})
                self.assertFalse(result["ground_reception_observed"])
                self.assertEqual(
                    result, json.loads((Path(d) / "radio.json").read_bytes())
                )
                serial.assert_not_called()

    def test_slow_and_lost_frames(self):
        self.assertAlmostEqual(airtime_ms(SX), 71.936)
        slow = LoRaSPI(kind="lora-sx1276", spreading_factor=12)
        self.assertAlmostEqual(airtime_ms(slow), 1810.432)
        rows = [replace(PACKET, seq=i, time_ms=i * 200) for i in range(11)]
        run = simulate(slow, rows)
        self.assertEqual(
            [r["status"] for r in run.rows],
            ["simulated_rx"] + 9 * ["busy"] + ["simulated_rx"],
        )
        drop = simulate(IEEE.model_copy(update={"loss_probability": 1.0}), rows)
        self.assertTrue(all(row["status"] == "lost" for row in drop.rows))

    def test_no_ground_warmup_and_trace_rejects_missing_ticks(self):
        rows = [{**vars(PACKET), "time_s": i / 200} for i in range(-400, 41)]
        self.assertEqual([p.time_ms for p in samples(IEEE, rows)], [0, 100, 200])
        del rows[-2]
        with self.assertRaises(ValueError):
            samples(IEEE, rows)

    def test_spi_identity_and_frequency_before_writes(self):
        with patch("serial.Serial") as factory:
            with (
                self.assertRaises(ValueError),
                open_radio(SX, "mock", None, receive=True),
            ):
                self.fail()
            factory.assert_not_called()
            port = factory.return_value.__enter__.return_value
            port.read_until.return_value = b"UARC-LORA/1 SX1276\n"
            with (
                self.assertRaises(RuntimeError),
                open_radio(SX, "mock", 900.0, receive=False),
            ):
                self.fail()
            port.write.assert_not_called()
            port.read_until.side_effect = [
                b"UARC-LORA/1",
                b" SX1262\n",
                b"+REA",
                b"DY\r\n",
            ]
            port.write.side_effect = len
            with open_radio(SX, "mock", 900.0, receive=True):
                port.write.assert_called_once_with(
                    b"OPEN RX 900.000000 125 7 5 2 0.0\n"
                )

    def test_stalled_sender_drops_instead_of_blocking_control(self):
        started, release = Event(), Event()

        def write(data):
            started.set()
            if not release.wait(2):
                raise TimeoutError("radio stalled")
            return len(data)

        device = Mock()
        device.write.side_effect = write
        with Sender(UART, device, b"") as sender:
            sender.offer({**vars(PACKET), "time_s": 0.0})
            self.assertTrue(started.wait(1))
            sender.offer({**vars(PACKET), "time_s": 0.2})
            self.assertEqual(sender.rows[1]["status"], "busy")
            release.set()
        self.assertEqual(sender.rows[0]["status"], "written")
        device.write.assert_called_once()
        # Invalid telemetry from the control loop records an error without raising.
        with Sender(UART, device, b"") as sender:
            sender.offer({**vars(PACKET), "time_s": 0.0, "height_m": float("nan")})
            self.assertIsNotNone(sender.error)

    def test_serial_error_and_nonmatching_status(self):
        device = Mock()
        device.write.side_effect = len
        with patch(
            "app.radio.transport.read_events",
            return_value=[Status(5, 0), Status(1, 36)],
        ):
            self.assertEqual(send_one(device, Decoder(IEEE), b"x", 1), "error_36")
        with (
            patch("app.radio.transport.read_events", return_value=[Status(2, 0)]),
            Sender(IEEE, device, ADDRESS) as sender,
        ):
            sender.submit(replace(PACKET, seq=0))
        self.assertIn("timeout", sender.error)
        self.assertEqual(sender.rows[0]["status"], "failed")

    def test_receive_gaps_and_duplicates_per_source(self):
        events = [
            Received(replace(PACKET, seq=i), src)
            for i, src in ((5, "A"), (12, "B"), (7, "A"), (7, "A"), (13, "B"))
        ]
        with patch("app.radio.session.read_events", return_value=events):
            run = receive(IEEE, None, 1)
        self.assertEqual((run.gaps, run.repeated_or_old), (1, 1))
        self.assertEqual(len(run.rows), 5)

    def test_uart_cli_end_to_end_with_mock_serial_and_persistent_capture(self):
        with (
            TemporaryDirectory() as temp,
            patch("serial.Serial") as factory,
            redirect_stdout(StringIO()),
        ):
            root = Path(temp)
            path = root / "control.csv"
            path.write_text(
                "time_s,state,event,reason,sensor_status,pressure_pa,height_m,velocity_m_s\n"
                "0,4,0,0,37,100000,24,-1\n",
                encoding="utf-8",
            )
            common = ["--port", "mock", "--config", str(RADIOS / "lora-uart.json")]
            port = factory.return_value.__enter__.return_value
            port.write.side_effect = len
            with patch(
                "sys.argv",
                [
                    "radio",
                    "send",
                    *common,
                    "--input",
                    str(path),
                    "--output",
                    str(root / "send"),
                ],
            ):
                main()
            wire = port.write.call_args.args[0]
            port.in_waiting = len(wire)
            port.read.side_effect = [wire[:10], wire[10:]]
            with (
                patch(
                    "sys.argv",
                    [
                        "radio",
                        "receive",
                        *common,
                        "--output",
                        str(root / "rx"),
                        "--seconds",
                        "1",
                    ],
                ),
                patch(
                    "app.radio.transport.time.monotonic",
                    side_effect=[0, 0.1, 0.2, 0.21, 1.1],
                ),
            ):
                main()
            capture = json.loads((root / "rx/received.jsonl").read_bytes())
            result = json.loads((root / "rx/radio.json").read_bytes())
            self.assertEqual(capture["height_m"], 24)
            self.assertAlmostEqual(capture["rx_elapsed_ms"], 210)
            self.assertTrue(result["ground_reception_observed"])
            self.assertEqual(port.write.call_count, 1)
