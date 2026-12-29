"""Schematic-to-design round trips and native sensor/landing integration."""

import gc
import json
import os
import tempfile
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.avionics.firmware_sensors import MOTION, PRESSURE, SensorPair, adapt_sensors
from app.avionics.flight import GROUND_TICKS, ground_samples, paced_host
from app.avionics.link import connect_offline
from app.avionics.probes import exchange
from app.avionics.schematic import apply_circuit, read_circuit
from app.bridge import DesktopBridge
from app.design_files import validate_design_file
from app.schemas import Circuit, SensorSuite

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


class CircuitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.design = validate_design_file((EXAMPLES / "design.json").read_bytes())
        self.design.flight.sensors = SensorSuite.model_validate_json(
            (EXAMPLES / "avionics-sensors.json").read_bytes()
        )

    def parse(self, name, data):
        path = self.root / name
        path.write_text(data, encoding="utf-8")
        return read_circuit(path)

    def test_tel_continuation_defaults_and_round_trip(self):
        circuit = self.parse(
            "flight.tel",
            """$PACKAGES
HDR ! HDR ! 'Module' ; H1 LoRa BMP581barometer ,
  EBIMUV4
$NETS
SCL ; BMP581barometer.1 H1.2
SDA ; H1.1 BMP581barometer.2
TX8 ; H1.3 LoRa.3
RX8 ; LoRa.4 H1.4
$END
""",
        )
        self.assertEqual(circuit.net_count, 4)
        self.assertEqual(circuit.radios[0].kind, "lora-uart")
        self.assertEqual(circuit.parts[0].signals, ["RX8", "TX8"])
        self.assertTrue(any("EBIMU" in n for n in circuit.notes))
        self.design.flight.sensors.barometer.noise_rms = 0.123
        d = apply_circuit(self.design, circuit)
        self.assertEqual(d.flight.sensors, self.design.flight.sensors)
        self.assertIsNone(self.design.circuit)
        self.assertEqual(validate_design_file(d.model_dump_json()), d)

    def test_kicad_only_uses_placed_parts_and_no_nested_files(self):
        c = self.parse(
            "flight.kicad_sch",
            """(kicad_sch
          (lib_symbols (symbol "unused" (property "Value" "BMP390")))
          (sheet (property "Sheetfile" "../other.kicad_sch"))
          (symbol (lib_id "UARC:BMI088") (property "Reference" "U1"))
          (symbol (property "Reference" "U2") (property "Value" "MS5611-01BA03"))
          (symbol (dnp yes) (property "Reference" "U4") (property "Value" "BMP581"))
          (symbol (property "Reference" "R1") (property "Value" "XBee 3 PRO Zigbee")))""",
        )
        d = apply_circuit(self.design, c)
        self.assertEqual(len(c.parts), 3)
        self.assertEqual(c.radios[0].kind, "xbee3-zigbee")
        self.assertEqual(
            SensorPair.from_suite(d.flight.sensors),
            SensorPair("bmi088", "ms5611-01ba03"),
        )
        self.assertEqual(d.flight.sensors.gyroscope.position_m, 0.4)
        self.assertEqual(d.flight.sensors.seed, 42)
        self.assertEqual(d.components, self.design.components)

    def test_xml_net_pin_sheet_and_ambiguous_selection(self):
        c = self.parse(
            "flight.net",
            """(export (components (comp (ref U1) (value BMP388))
          (comp (ref U2) (value BMP390)) (comp (ref R1) (value XBee3)))
          (nets (net (name /SDA) (node (ref U1) (pin 1)))))""",
        )
        self.assertEqual(
            apply_circuit(self.design, c).flight.sensors, self.design.flight.sensors
        )
        self.assertEqual(c.parts[0].signals, ["SDA"])
        self.assertFalse(c.radios)
        self.assertTrue(c.notes)
        c = self.parse(
            "a.xml",
            '<export><components><comp ref="U1"><value>ICM-42688-P</value></comp></components></export>',
        )
        self.assertEqual(
            SensorPair.from_suite(apply_circuit(self.design, c).flight.sensors).motion,
            "icm-42688-p",
        )
        c = self.parse(
            "a.csv", "Board (Teensy 4.1),Net,Module,Pin\nD1,RX8,LoRa,1\nD2,TX8,LoRa,2\n"
        )
        self.assertEqual(c.parts[0].model, "Teensy 4.1")
        self.assertEqual(c.radios[0].kind, "lora-uart")

    def test_single_part_with_alternatives_never_selects_the_first_model(self):
        circuit = self.parse(
            "options.net",
            """(export (components
                (comp (ref U1) (value "BMP388 / BMP390"))
                (comp (ref U2) (value "XBee 3 PRO IEEE 802.15.4 or Zigbee"))
                (comp (ref U3) (value "LoRa SX1262 / SX1276"))))""",
        )
        updated = apply_circuit(self.design, circuit)
        self.assertEqual(updated.flight.sensors, self.design.flight.sensors)
        self.assertEqual(circuit.parts[0].role, "other")
        self.assertEqual(len(circuit.notes), 3)
        self.assertFalse(circuit.radios)

    def test_names_the_gps_radio_and_converter_and_keeps_added_modules(self):
        rows = "Board (Teensy 4.1),Net,Module,Pin\n"
        c = self.parse(
            "modules.csv",
            rows + "D25,RX6,Holybro M10 GPS,1\nD24,TX6,Holybro M10 GPS,2\n"
            "D34,RX8,EBYTE E220-900T22S,1\nD35,TX8,EBYTE E220-900T22S,2\n"
            "VIN,5V,LM2596S-ADJ,1\n",
        )
        self.assertEqual(
            [(p.model, p.role) for p in c.parts[1:]],
            [
                ("Holybro M10 GPS", "gps"),
                ("E220-900T22S", "radio"),
                ("LM2596", "power"),
            ],
        )
        self.assertEqual(c.parts[1].signals, ["RX6", "TX6"])
        self.assertEqual([r.kind for r in c.radios], ["lora-e220"])
        self.assertEqual((c.radios[0].baud, c.notes), (9600, []))

        added = [p.model_copy(update={"added": True}) for p in c.parts[2:]]
        self.design.circuit = Circuit(
            filename="modules", format="manual", net_count=0, parts=added,
            radios=c.radios, notes=[],
        )  # fmt: skip
        saved = validate_design_file(self.design.model_dump_json())
        self.assertEqual(saved.circuit, self.design.circuit)
        plain = self.parse("plain.csv", rows + "D18,SDA,LM2596,1\n")
        merged = apply_circuit(self.design, plain).circuit
        self.assertEqual(
            [(p.model, p.added) for p in merged.parts],
            [("Teensy 4.1", False), ("LM2596", False), ("E220-900T22S", True)],
        )
        self.assertEqual([r.kind for r in merged.radios], ["lora-e220"])
        with self.assertRaises(ValueError):
            Circuit.model_validate({**merged.model_dump(), "sha256": None})

    def test_names_common_modules_without_confusing_similar_parts(self):
        named = {
            "Matek NEO-M9N": ("NEO-M9N", "gps"),
            "GY-NEO6MV2 GPS": ("NEO-6M", "gps"),
            "EBYTE E22-900T22S": ("E22-900T22S", "radio"),
            "E32-433T20D LoRa": ("E32-433T20D", "radio"),
            "HC-12": ("HC-12", "radio"),
            "Holybro SiK Telemetry Radio V3": ("Holybro SiK V3", "radio"),
            "RFM95W SX1276": ("RFM95W", "radio"),
            "L7805CV": ("LM7805", "power"),
            "AMS1117-3.3": ("AMS1117", "power"),
            "W25Q128JVSIQ": ("W25Q128", "other"),
            "MB85RC256V FRAM": ("MB85RC256V", "other"),
            "BMP280": ("BMP280", "barometer"),
            "LSM6DSO32TR": ("LSM6DSO32", "imu"),
        }
        rows = [f"D{i},N{i},{name},1" for i, name in enumerate(named)]
        rows += ["D30,A,74HC125,1", "D31,B,SN74HC12N,1", "D32,C,78051 header,1"]
        c = self.parse("parts.csv", "Teensy 4.1,Net,Module,Pin\n" + "\n".join(rows))
        found = {p.reference: (p.model, p.role) for p in c.parts if p.role != "board"}
        self.assertEqual(found, named)
        self.assertEqual(
            {r.kind: r.baud for r in c.radios},
            {
                "lora-e22": 9600,
                "lora-e32": 9600,
                "hc12": 9600,
                "sik": 57600,
                "lora-sx1276": 115200,
            },
        )

    def test_reject_bad_files_and_conflicting_imu(self):
        for name, data in (
            ("bad.net", "(" * 1000),
            ("bad.net", "(export"),
            ("blank.tel", "$NETS"),
            ("e.xml", "<!DOCTYPE x><export/>"),
            ("art.pdf", "PDF"),
            ("empty.kicad_sch", "(kicad_sch)"),
            ("bin.tel", "x\x00y"),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.parse(name, data)
        self.design.flight.sensors.gyroscope.preset_id = "bmi088"
        with self.assertRaisesRegex(ValueError, "matching"):
            SensorPair.from_suite(self.design.flight.sensors)
        with self.assertRaises(ValueError):
            adapt_sensors("unfamiliar flight revision")

    def test_bridge_native_open_and_cancel(self):
        self.parse(
            "simple.net", "(export (components (comp (ref U1) (value LPS22HH))))"
        )
        bridge = DesktopBridge(library_dir=self.root)
        with patch(
            "webview.windows",
            [SimpleNamespace(create_file_dialog=lambda *a, **kw: None)],
        ):
            self.assertIsNone(bridge.import_schematic(self.design.model_dump_json()))
        dialog = SimpleNamespace(
            create_file_dialog=lambda *a, **kw: [str(self.root / "simple.net")]
        )
        with patch("webview.windows", [dialog]):
            d = bridge.import_schematic(self.design.model_dump_json())
        self.assertEqual(d["flight"]["sensors"]["barometer"]["preset_id"], "lps22hh")
        self.assertNotIn(str(self.root), json.dumps(d["circuit"]))

    def test_pacing_restored_and_stationary_input_repeatable(self):
        enabled = gc.isenabled()
        with self.assertRaisesRegex(RuntimeError, "interrupt"), paced_host(True):
            self.assertFalse(gc.isenabled())
            raise RuntimeError("interrupt")
        self.assertEqual(gc.isenabled(), enabled)
        env = SimpleNamespace(
            elevation=15, pressure=lambda _: 100000, gravity=lambda _: 9.80665
        )
        trace = ground_samples(self.design.flight.sensors, env)
        self.assertEqual(trace, ground_samples(self.design.flight.sensors, env))
        self.assertEqual(len(trace), GROUND_TICKS)
        self.assertEqual(trace[0][0], trace[3][0])
        self.assertNotEqual(trace[3][0], trace[4][0])


@unittest.skipUnless(
    os.getenv("UARC_VIRTUAL_CANDIDATE"), "requires offline virtual build"
)
class FlightSensorTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(os.environ["UARC_VIRTUAL_CANDIDATE"])
        meta = json.loads((self.folder / "bench.json").read_bytes())
        if not meta["virtual_drivers"].get("sensor_selection"):
            self.skipTest("requires a current selectable sensor build")

    def test_all_native_sensor_pairs(self):
        for m, p in product(MOTION, PRESSURE):
            with (
                self.subTest(m=m, p=p),
                tempfile.TemporaryDirectory() as tmp,
                connect_offline(
                    self.folder, Path(tmp) / "state", pair=SensorPair(m, p)
                ) as b,
            ):
                for i in range(420):
                    r = exchange(
                        b,
                        i,
                        1 if i < 400 else 3,
                        (100000 if i < 400 else 99990, 0, 0, 1, 0, 0, 0),
                    )
                self.assertEqual(r["sensor_status"] & 5, 5)
                self.assertGreater(r["baro_samples"], 90)
                self.assertGreater(r["height_m"], 0)

    def test_command_and_descent_alone_do_not_imply_landing(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            connect_offline(self.folder, Path(tmp) / "state") as b,
        ):
            for i in range(2700):
                t = (i - 400) / 200
                # Rise, descend, hover above the pad, then settle near the ground.
                h = (
                    max(0, 10 * t)
                    if t <= 4
                    else max(10, 40 - 15 * (t - 4))
                    if t < 8
                    else 0
                )
                noise = 0.05 if i % 8 < 4 else -0.05
                r = exchange(
                    b,
                    i,
                    1 if i < 400 else 3,
                    (100000 - 12 * h + noise, 0, 0, 1, noise, 0, 0),
                )
                if t < 9.2:
                    self.assertNotEqual(r["state_name"], "LANDED")
            self.assertEqual(r["state_name"], "LANDED")
            self.assertEqual(r["commands"], 1)
