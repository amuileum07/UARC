"""EBIMU, FRAM and battery voltage of a sketch. The attitudes are set by hand."""

import re
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from math import cos, radians, sin
from pathlib import Path

from app.avionics.firmware import prepare_design, run_test
from app.avionics.firmware_sensors import SensorPair
from app.avionics.labels import ISSUES
from app.avionics.sketch import (
    MODULES,
    Board,
    build_sketch,
    describe_modules,
    judge_modules,
)
from app.avionics.toolchain import find_compiler
from app.schemas import RocketDesign
from app.schemas.firmware import McuSettings

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
COMPILER = find_compiler()
# Prints every EBIMU line with its time. The button on pin 5 starts the commands.
SKETCH = """
#include <Wire.h>
byte more[2048];
uint32_t begun;
void setup() {
  Serial.begin(115200);
  Serial2.addMemoryForRead(more, sizeof more);
  Serial2.begin(115200);
  Wire1.begin();
  Wire1.beginTransmission(0x50);
  Wire1.write(0x7f); Wire1.write(0xfe);
  Wire1.write(1); Wire1.write(0); Wire1.write('A');
  Serial.printf("W %d\\n", Wire1.endTransmission());
  Wire1.beginTransmission(0x50);
  Wire1.write(0x7f); Wire1.write(0xfe);
  Wire1.endTransmission(false);
  Wire1.requestFrom(0x50, 3);
  Serial.print("M");
  while (Wire1.available()) Serial.printf(" %d", Wire1.read());
  Wire1.beginTransmission(0x7c); Wire1.write(0xa0); Wire1.endTransmission(false);
  Wire1.requestFrom(0x7c, 3);
  Serial.print("\\nID");
  while (Wire1.available()) Serial.printf(" %02X", Wire1.read());
  int coarse = analogRead(A0);
  analogReadResolution(12);
  Serial.printf("\\nADC %d %d %d\\n", coarse, analogRead(15), analogRead(A5));
  begun = millis();
}
void command(const char *text) {
  while (Serial2.available()) Serial2.read();
  Serial2.print(text);
  Serial.printf("CMD %s ", text);
  uint32_t start = millis(), last = start;
  bool answered = false;
  while (millis() - start < 1000) {
    if (!Serial2.available()) continue;
    char c = Serial2.read();
    if (c == '<') answered = true;
    if (answered && (c == '*' || c == 'U')) { Serial.printf(" +%lu", (unsigned long)(millis() - last)); break; }
    if (answered) { Serial.print(c); last = millis(); }
  }
  Serial.println();
}
void hexFrame(const char *name, int n) {
  byte b[64];
  while (Serial2.available()) Serial2.read();
  delay(200);
  for (int last = 0; Serial2.available();) {
    int c = Serial2.read();
    if (c == 0x55 && last == 0x55) break;
    last = c;
  }
  b[0] = b[1] = 0x55;
  int got = 2 + Serial2.readBytes(b + 2, n - 2);
  Serial.printf("%s %d", name, got);
  for (int i = 0; i < got; i++) Serial.printf(" %02X", b[i]);
  Serial.println();
}
void loop() {
  static bool done = false;
  static String line;
  if (!done && millis() - begun > 500 && Serial2.available()) {
    done = true;
    command("<ver>"); command("<sor20>"); command("<sog1>"); command("<soa1>"); command("<nope>");
    command("<sor0>");
    while (Serial2.available()) Serial2.read();
    Serial2.write('*'); delay(20);
    Serial.printf("POLL %d ", Serial2.available());
    Serial.println(Serial2.readStringUntil('\\n'));
    command("<sor20>"); command("<soc2>"); hexFrame("HEX", 22);
    command("<soc1>"); command("<sb8>");
    Serial2.begin(921600);
    Serial.println("FAST");
  }
  while (Serial2.available()) {
    char c = Serial2.read();
    if (c == '\\n') { Serial.printf("L %lu %s\\n", (unsigned long)millis(), line.c_str()); line = ""; }
    else if (c != '\\r') line += c;
  }
  delay(1);
}
"""
# The wiring of a Teensy 4.1 pin map: attitude over UART, pressure over I2C.
FLIGHT = """
#include <Wire.h>
#include "Baro.h"
byte more[512];
const int FIRE = 40;
float ground = 0, top = 0, filtered = 0, up = 1;
int sum = 0;
bool flying = false;
void setup() {
  pinMode(FIRE, OUTPUT);
  Serial.begin(115200);
  Serial2.addMemoryForRead(more, sizeof more);
  Serial2.begin(115200);
  Wire.begin();
  baroBegin();
  delay(200);
  for (int i = 0; i < 50; i++) { ground += baroHeight() / 50; delay(20); }
}
void loop() {
  static char line[80];
  static int used = 0;
  while (Serial2.available()) {
    char c = Serial2.read();
    if (c == '*') used = 0;
    if (used < 79) line[used++] = c;
    if (c == '\\n') {
      line[used] = 0; used = 0;
      float r, p, y, ax, ay, az;
      if (sscanf(line, "*%f,%f,%f,%f,%f,%f", &r, &p, &y, &ax, &ay, &az) == 6) {
        up = az;
        sum = az > 2.5 ? sum + 1 : 0;
        if (sum > 10) flying = true;
      }
    }
  }
  static uint32_t last = 0;
  if (millis() - last < 20) return;
  last = millis();
  filtered += 0.5 * (baroHeight() - ground - filtered);
  if (analogRead(A0) < 400) return; // Battery too low to fire.
  if (!flying) return;
  if (filtered > top) top = filtered;
  if (filtered < top - 3) digitalWrite(FIRE, HIGH);
}
"""
BARO = """
#pragma once
#include <Wire.h>
// BMP581 in continuous mode.
static void put(int reg, int value) {
  Wire.beginTransmission(0x47); Wire.write(reg); Wire.write(value); Wire.endTransmission();
}
static void baroBegin() { put(0x36, 0x40); put(0x37, 0x80 | 0x0f << 2 | 1); }
static float baroHeight() {
  Wire.beginTransmission(0x47); Wire.write(0x20); Wire.endTransmission(false);
  Wire.requestFrom(0x47, 3);
  long raw = Wire.read(); raw |= (long)Wire.read() << 8; raw |= (long)Wire.read() << 16;
  return 44330 * (1 - pow(raw / 64.0 / 101325, 0.190295));
}
"""


def wiring(**changes):
    values = {
        "id": "a" * 32,
        "name": "Main",
        "board": "teensy41",
        "deploy_pins": [40],
        "imu_serial": 2,
        "fram_address": 0x50,
        "battery_pins": [14, 15],
        "battery_v": 7.5,
        "battery_divider": 5,
    }
    return McuSettings.model_validate({**values, **changes})


def turned(angle, *axis):
    half = radians(angle) / 2
    return (cos(half), *(sin(half) * x for x in axis))


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class PinMapModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        cls.design = prepare_design(design)
        code = cls.root / "probe"
        code.mkdir()
        (code / "probe.ino").write_text(SKETCH, encoding="utf-8")
        cls.build = cls.root / "build"
        cls.source_id = build_sketch(
            code,
            cls.build,
            COMPILER,
            "teensy41",
            SensorPair.from_suite(cls.design.flight.sensors),
        )
        # Body axes at rest: X east, Y north, Z (nose) up.
        cls.cases = {
            "level": (wiring(), turned(0, 1, 0, 0), 9, (0, 0, 1), {}),
            # The nose leans 30 degrees to the east.
            "east": (wiring(), turned(30, 0, 1, 0), 0.6, (-0.5, 0, 0.866), {}),
            "north": (wiring(), turned(-30, 1, 0, 0), 0.6, (0, -0.5, 0.866), {}),
            "spun": (wiring(), turned(40, 0, 0, 1), 0.6, (0, 0, 1), {}),
            "side": (
                wiring(nose_axis="+x"),
                turned(60, 0, 1, 0),
                0.6,
                (-0.866, 0, 0.5),
                {},
            ),
            "saved": (
                wiring(imu_setup="<sor50><sof2><soa3><som1><bad1>"),
                turned(90, 0, 1, 0),
                0.6,
                (-3, 0, 0),
                {},
            ),
            "silent": (wiring(), turned(0, 1, 0, 0), 0.6, (0, 0, 1), {40: 4}),
            "slow": (wiring(imu_baud=57600), turned(0, 1, 0, 0), 0.6, (0, 0, 1), {}),
        }
        with ThreadPoolExecutor(4) as pool:
            cls.runs = dict(zip(cls.cases, pool.map(cls.drive, cls.cases), strict=True))

    @classmethod
    def drive(cls, name):
        """Feed one constant attitude. Launched from the first tick."""
        mcu, quaternion, seconds, force, faults = cls.cases[name]
        log = cls.root / f"{name}.txt"
        flags = 2
        with Board(
            cls.build, cls.source_id, mcu, log, datetime(2026, 1, 1, tzinfo=UTC)
        ) as board:
            for seq in range(round(seconds * 200)):
                flags |= faults.get(seq, 0)
                sample = (101325, *force, 1, 2, 3)
                reply = board.exchange(seq, flags, sample, (0,) * 6, quaternion)
        return reply.modules, log.read_text("utf-8", "replace")

    def lines(self, name):
        found = re.findall(r"^L (\d+) \*(\S+)$", self.runs[name][1], re.M)
        return [(int(t), [float(v) for v in values.split(",")]) for t, values in found]

    def test_angles_have_the_signs_of_the_manual(self):
        """X starts to the south and Y to the east. Pitch and yaw turn left-handed."""
        for name, expected in {
            "level": (0, 0, -90),
            # +X looks east in the simulator, a quarter turn from the zero of the yaw.
            "east": (0, -30, -90),
            "north": (-30, 0, -90),
            "spun": (0, 0, -130),
        }.items():
            with self.subTest(name):
                _, angles = self.lines(name)[1]
                for got, want in zip(angles, expected, strict=True):
                    self.assertAlmostEqual(got, want, delta=0.011)
        # The nose is the sensor's X, 30 degrees above the horizon.
        _, (_, pitch, _) = self.lines("side")[1]
        self.assertAlmostEqual(pitch, 30, delta=0.011)

    def test_factory_output_is_a_line_every_10_ms(self):
        times = [t for t, _ in self.lines("east")]
        self.assertGreater(len(times), 30)
        gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
        self.assertTrue(all(9 <= gap <= 11 for gap in gaps), gaps)

    def test_commands_answer_first_and_pause_the_data(self):
        text = self.runs["level"][1]
        answers = dict(re.findall(r"^CMD (<\w+>) +(<\w+>)", text, re.M))
        self.assertEqual(answers["<ver>"], "<imu9dofv400>")
        self.assertEqual(answers["<nope>"], "<er>")
        self.assertEqual(answers["<sb8>"], "<ok>")
        pauses = [
            int(ms) for ms in re.findall(r"^CMD <(?:ver|so\w1)> .* \+(\d+)", text, re.M)
        ]
        self.assertGreaterEqual(len(pauses), 3)
        for pause in pauses:
            self.assertAlmostEqual(pause, 500, delta=4)
        poll = re.search(r"^POLL (\d+) \*(\S+)", text, re.M)
        values = [float(v) for v in poll[2].split(",")]
        self.assertEqual(int(poll[1]), len(poll[2]) + 3)
        self.assertEqual(len(values), 9)
        self.assertEqual(values[3:], [1, 2, 3, 0, 0, 1])
        fast = text[text.index("FAST") :]
        self.assertRegex(fast, r"L \d+ \*0\.00,")

    def test_binary_output_carries_scaled_values_and_a_checksum(self):
        raw = re.search(r"^HEX 22 (.*)$", self.runs["level"][1], re.M)[1]
        frame = bytes.fromhex(raw)
        self.assertEqual(frame[:2], b"\x55\x55")
        self.assertEqual(struct.unpack(">H", frame[-2:])[0], sum(frame[:-2]))
        self.assertEqual(
            struct.unpack(">9h", frame[2:-2]), (0, 0, -9000, 10, 20, 30, 0, 0, 1000)
        )

    def test_saved_settings_apply_from_the_start(self):
        modules, _ = self.runs["saved"]
        (first, values), (second, _) = self.lines("saved")[1:3]
        self.assertAlmostEqual(second - first, 50, delta=1)
        self.assertEqual(len(values), 4 + 3 + 3)
        self.assertAlmostEqual(sum(v * v for v in values[:4]), 1, delta=1e-3)
        # Body X points down, so 3 g along -X accelerates upward with 2 g.
        self.assertEqual([abs(v) for v in values[4:7]], [0, 0, 2])
        self.assertEqual(values[7:], [0, 0, 0])
        self.assertEqual(modules["imu_rejected"], 1)
        told = describe_modules(modules, self.cases["saved"][0])
        self.assertTrue(any("0으로 보냄" in line for line in told))
        self.assertTrue(any("쿼터니언" in line for line in told))

    def test_a_lost_sensor_sends_nothing_and_a_wrong_speed_is_named(self):
        self.assertLess(max(t for t, _ in self.lines("silent")), 210)
        for name, expected in (("east", []), ("slow", ["ebimu_baud"])):
            modules = self.runs[name][0]
            self.assertEqual(judge_modules(modules, self.cases[name][0]), expected)
            self.assertLessEqual(set(expected), set(ISSUES))
        idle = {**dict.fromkeys(MODULES, 0), "radios": [], "phone": {}}
        self.assertEqual(judge_modules(idle, wiring()), ["ebimu_not_started"])
        self.assertEqual(
            judge_modules({**idle, "imu_baud": 9600, "imu_speed": 9600}, wiring()),
            ["ebimu_not_read"],
        )

    def test_fram_and_battery_pins(self):
        modules, text = self.runs["east"]
        self.assertIn("W 0\nM 1 0 65\nID 00 A5 10\n", text)
        # 7.5 V behind a 5:1 divider is 1.5 V of 3.3 V. Other inputs stay at half.
        self.assertIn(
            f"ADC {int(1.5 / 3.3 * 1024)} {int(1.5 / 3.3 * 4096)} 2048\n", text
        )
        self.assertEqual(modules["battery_reads"], 2)
        self.assertEqual((modules["fram_written"], modules["fram_read"]), (3, 3))

    def test_flight_with_the_wiring_of_a_pin_map(self):
        code = self.root / "flight"
        code.mkdir()
        (code / "flight.ino").write_text(FLIGHT, encoding="utf-8")
        (code / "Baro.h").write_text(BARO, encoding="utf-8")
        saved = {"imu_setup": "<soa1>", "launch_pin": 22, "battery_divider": 3}

        def fly(item):
            name, changes = item
            return run_test(
                code, self.design, wiring(**saved, **changes), self.root / name
            )

        with ThreadPoolExecutor(2) as pool:
            good, flat = pool.map(fly, {"good": {}, "flat": {"battery_v": 3.0}}.items())
        cases = {case.name: case for case in good.cases}
        for name in ("nominal", "pad"):
            self.assertTrue(cases[name].passed, cases[name])
        self.assertTrue(any("EBIMU 자료" in line for line in good.modules))
        self.assertEqual(flat.cases[0].issues, [ISSUES["not_fired"]])

    def test_a_pin_without_a_converter_is_refused(self):
        with self.assertRaisesRegex(ValueError, "2번 핀은 전압"):
            run_test(
                self.root / "probe",
                self.design,
                wiring(battery_pins=[2]),
                self.root / "refused",
            )


if __name__ == "__main__":
    unittest.main()
