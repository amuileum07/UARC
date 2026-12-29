"""Virtual GPS receivers and radios on a sketch's serial ports. One build, many wirings."""

import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.avionics.firmware import FirmwareTests, prepare_design
from app.avionics.firmware_sensors import SensorPair
from app.avionics.labels import ISSUES
from app.avionics.sketch import (
    build_sketch,
    describe_modules,
    judge_modules,
    launch_time,
    run_case,
)
from app.avionics.toolchain import find_compiler
from app.design import compile_design
from app.schemas import RocketDesign
from app.schemas.firmware import McuSettings
from app.schemas.radio import RADIO_SETTINGS

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
COMPILER = find_compiler()
# Serial2 keeps the 64-byte buffer. Serial8 sends more than the air rate carries.
SKETCH = """
char line[128]; int used = 0; uint32_t last = 0; byte big[256], more[256];
void setup() {
  Serial.begin(115200);
  Serial6.addMemoryForRead(big, sizeof big);
  Serial4.addMemoryForRead(more, sizeof more);
  Serial2.begin(115200); Serial6.begin(115200);
  Serial7.begin(9600); Serial8.begin(9600);
  pinMode(28, OUTPUT); pinMode(29, OUTPUT); pinMode(30, INPUT);
  digitalWrite(28, HIGH); digitalWrite(29, HIGH);
  Serial4.begin(38400); Serial5.begin(9600);
  byte ask[] = {0xC1, 0, 6}, set[] = {0xC0, 2, 1, 0x64}, reply[9];
  byte ask32[] = {0xC1, 0xC1, 0xC1}, set32[] = {0xC2, 0, 1, 0x1C, 0x17, 0x44};
  Serial7.write(ask, 3); show(reply, Serial7.readBytes(reply, 9));
  Serial7.write(set, 4); show(reply, Serial7.readBytes(reply, 4));
  digitalWrite(28, LOW); // M1 alone opens the registers of the E22.
  Serial7.write(ask, 3); show(reply, Serial7.readBytes(reply, 9));
  digitalWrite(28, HIGH);
  Serial7.write(ask32, 3); show(reply, Serial7.readBytes(reply, 6));
  Serial7.write(set32, 6); show(reply, Serial7.readBytes(reply, 6));
  digitalWrite(28, LOW); digitalWrite(29, LOW);
}
void show(byte *data, int n) {
  Serial.print("REG");
  for (int i = 0; i < n; i++) Serial.printf(" %02X", data[i]);
  Serial.println();
}
void gps(HardwareSerial &port) {
  while (port.available()) {
    char c = port.read();
    if (c == '$') used = 0;
    if (used < 127) line[used++] = c;
    if (c == '\\n') { line[used] = 0; if (!strncmp(line + 3, "GGA", 3)) Serial.print(line); used = 0; }
  }
}
void loop() {
  gps(Serial2); gps(Serial4); gps(Serial5); gps(Serial6);
  if (millis() - last >= 1000) {
    last = millis();
    uint32_t begin = micros();
    for (int i = 0; i < 50; i++) Serial7.write('x');
    Serial7.flush();
    if (last > 5000 && last < 6500) {
      uint32_t spent = micros() - begin; delay(20);
      Serial.printf("TX %lu AUX %d", (unsigned long)spent, digitalRead(30));
      delay(1000); Serial.printf(" %d\\n", digitalRead(30));
    }
    for (int i = 0; i < 900; i++) Serial8.write('x');
  }
  delay(20);
}
"""


def wiring(**changes):
    """Settings of one MCU. The lora_* names are those that UARC 0.8 saved."""
    values = {"id": "a" * 32, "name": "Main", "board": "teensy41", "deploy_pins": [40]}
    return McuSettings.model_validate({**values, **changes})


def radio(serial, **changes):
    return {"radios": [{"serial": serial, **changes}]}


class WiringTests(unittest.TestCase):
    def test_each_module_needs_its_own_port_and_pins_of_the_board(self):
        for changes in (
            {"gps_serial": 6, "lora_serial": 6},
            {"gps_serial": 2, "imu_serial": 2},
            {"imu_setup": "sor10"},
            {"battery_pins": [40]},
            {"battery_pins": [14], "battery_v": 12.6},
            radio(7, aux_pin=40),
            radio(7, m0_pin=28, aux_pin=28),
            radio(7, baud=250000),
            {"radios": [{"serial": 7}, {"serial": 7}]},
        ):
            with self.subTest(changes), self.assertRaises(ValueError):
                wiring(**changes)
        old = wiring(lora_serial=8, lora_model="e22", lora_m0_pin=28, lora_baud=19200)
        self.assertEqual(
            [(r.serial, r.model, r.m0_pin, r.baud) for r in old.radios],
            [(8, "e22", 28, 19200)],
        )
        self.assertEqual(wiring(**old.model_dump()), old)
        self.assertEqual(wiring(lora_model="e22").radios, [])
        shared = wiring(lora_serial=8, lora_m0_pin=28, lora_m1_pin=28)
        self.assertEqual(sorted(shared.pins), [28, 40])
        with tempfile.TemporaryDirectory() as folder:
            tests = FirmwareTests(Path(folder), Path(folder))
            with self.assertRaisesRegex(ValueError, "Serial2"):
                tests.save(wiring(board="esp32", deploy_pins=[4], gps_serial=6))

    def test_radio_profile_accepts_only_rates_of_the_module(self):
        for kind, changes in (
            ("lora-e220", {"baud": 250000}),
            ("lora-e220", {"air_rate_bps": 300}),
            ("lora-e32", {"air_rate_bps": 62500}),
            ("hc12", {"air_rate_bps": 2400}),
        ):
            with self.subTest(kind, **changes), self.assertRaises(ValueError):
                RADIO_SETTINGS.validate_python({"kind": kind, **changes})
        rates = {
            kind: RADIO_SETTINGS.validate_python({"kind": kind}).air_rate_bps
            for kind in ("lora-e220", "lora-e22", "lora-e32", "hc12", "sik")
        }
        self.assertEqual(list(rates.values()), [2400, 2400, 2400, 15000, 64000])


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class SerialModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        code = cls.root / "rocket"
        code.mkdir()
        (code / "rocket.ino").write_text(SKETCH, encoding="utf-8")
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        design = prepare_design(design)
        cls.config, _ = compile_design(design)
        cls.build = cls.root / "build"
        source_id = build_sketch(
            code,
            cls.build,
            COMPILER,
            "teensy41",
            SensorPair.from_suite(design.flight.sensors),
        )
        cls.wirings = {
            "good": wiring(
                gps_serial=6,
                lora_serial=7,
                lora_m0_pin=28,
                lora_m1_pin=29,
                lora_aux_pin=30,
            ),
            "crowded": wiring(gps_serial=2, lora_serial=8),
            "speed": wiring(gps_serial=6, gps_baud=9600, lora_serial=7, lora_baud=1200),
            "e22": wiring(
                gps_serial=4,
                gps_model="m9n",
                gps_baud=38400,
                lora_serial=7,
                lora_model="e22",
                lora_m0_pin=28,
                lora_m1_pin=29,
            ),
            "e32": wiring(
                gps_serial=5,
                gps_model="neo6m",
                gps_baud=9600,
                lora_serial=7,
                lora_model="e32",
                lora_m0_pin=28,
                lora_m1_pin=29,
            ),
            "hc12": wiring(lora_serial=8, lora_model="hc12"),
            "sik": wiring(lora_serial=8, lora_model="sik", lora_baud=57600),
            "closed": wiring(gps_serial=3, lora_serial=7, lora_m0_pin=5, lora_m1_pin=5),
        }

        def fly(item):
            name, mcu = item
            log = cls.root / f"{name}.txt"
            result, rows = run_case(
                "nominal", True, None, cls.build, source_id, cls.config, mcu, log
            )
            return name, (result["modules"], rows, log.read_text("utf-8"))

        with ThreadPoolExecutor(4) as pool:
            cls.flights = dict(pool.map(fly, cls.wirings.items()))

    def issues(self, name):
        found = judge_modules(self.flights[name][0], self.wirings[name])
        self.assertLessEqual(set(found), set(ISSUES))
        return found

    def test_gps_sentences_follow_the_simulated_flight(self):
        modules, rows, text = self.flights["good"]
        self.assertEqual(self.issues("good"), [])
        self.assertEqual(modules["gps_lost"], 0)
        self.assertGreaterEqual(modules["gps_read"], modules["gps_sent"] - 5)
        launch = launch_time(self.config.environment)
        elevation = self.config.environment.elevation
        heights = {round(row["time_s"] * 200): row["height_agl_m"] for row in rows}
        valid = invalid = 0
        for stamp, quality, height in re.findall(
            r"\$GNGGA,(\d{6}\.\d\d),(?:[^,]*,){4}(\d),\d\d,[\d.]+,([^,]*),", text
        ):
            clock = [float(stamp[i:j]) for i, j in ((0, 2), (2, 4), (4, 9))]
            start = launch.hour * 3600 + launch.minute * 60 + launch.second
            t = clock[0] * 3600 + clock[1] * 60 + clock[2] - start
            if quality == "0":
                invalid += 1
                self.assertEqual(height, "")
                self.assertTrue(0 <= t < 10, t)
            else:
                valid += 1
                self.assertAlmostEqual(
                    float(height) - elevation, heights[round(t * 200)], delta=0.06
                )
        self.assertGreater(valid, 50)
        self.assertGreater(invalid, 0)  # The motor exceeds the receiver's 4 g.

    def test_radio_answers_register_commands_and_reports_its_state(self):
        modules, _, text = self.flights["good"]
        self.assertIn("REG C1 00 06 00 00 62 00 17 00\n", text)
        self.assertIn("REG C1 02 01 64\n", text)
        spent, busy, idle = re.search(r"TX (\d+) AUX (\d) (\d)", text).groups()
        self.assertAlmostEqual(int(spent), 50 * 10e6 / 9600, delta=200)
        self.assertEqual((busy, idle), ("0", "1"))
        self.assertEqual(modules["radios"][0]["bytes"] % 50, 0)
        self.assertEqual(modules["radios"][0]["lost"], 0)

    def test_other_models_keep_their_own_registers_and_rates(self):
        modules, _, text = self.flights["e22"]
        self.assertIn("REG C1 00 06 00 00 00 62 00 12\n", text)
        self.assertEqual(self.issues("e22"), [])
        self.assertIn("$GNGGA", text)
        self.assertGreater(modules["gps_sent"], 0)
        modules, _, text = self.flights["e32"]
        self.assertIn("REG C0 00 00 1A 17 44\n", text)
        self.assertIn("REG C2 00 01 1C 17 44\n", text)
        self.assertEqual(self.issues("e32"), [])
        self.assertIn("$GPGGA", text)
        # One report of five sentences a second instead of five reports.
        self.assertLess(modules["gps_sent"] * 4, self.flights["good"][0]["gps_sent"])
        # The same 900 bytes a second overflow the E220 but not the HC-12.
        self.assertGreater(self.flights["crowded"][0]["radios"][0]["lost"], 100)
        self.assertEqual(self.flights["hc12"][0]["radios"][0]["lost"], 0)
        self.assertEqual(self.issues("sik"), ["lora_baud"])

    def test_buffers_overflow_as_on_the_board(self):
        modules, _, _ = self.flights["crowded"]
        self.assertGreater(modules["gps_lost"], 100)
        self.assertLess(modules["gps_read"], modules["gps_sent"])
        self.assertGreater(modules["radios"][0]["lost"], 100)
        lines = describe_modules(modules, self.wirings["crowded"])
        self.assertTrue(any("GPS 수신 버퍼" in line for line in lines))
        self.assertTrue(any("전송 속도보다 많이" in line for line in lines))

    def test_names_the_reason_that_a_module_stays_silent(self):
        self.assertEqual(self.issues("speed"), ["gps_baud", "lora_baud"])
        self.assertEqual(self.issues("closed"), ["gps_not_started", "lora_asleep"])
        idle = dict.fromkeys(self.flights["good"][0], 0)
        idle["radios"] = [dict.fromkeys(self.flights["good"][0]["radios"][0], 0)]
        self.assertEqual(
            judge_modules(idle, self.wirings["good"]),
            ["gps_not_started", "lora_not_started"],
        )
        self.assertEqual(judge_modules(idle, wiring()), [])
        self.assertEqual(describe_modules(idle, wiring()), [])


if __name__ == "__main__":
    unittest.main()
