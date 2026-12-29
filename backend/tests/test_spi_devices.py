"""Sensors and a flash chip on the SPI bus of a sketch."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from test_radio_link import COMPILER, settings

from app.avionics.firmware import _check_pins
from app.avionics.firmware_sensors import SensorPair
from app.avionics.sketch import Board, build_sketch, describe_modules, judge_modules
from app.schemas import RocketDesign

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SENSORS = r"""
#include <SPI.h>
#include <Wire.h>
SPISettings slow(1000000, MSBFIRST, SPI_MODE3);
void take(int cs, uint8_t reg, uint8_t *out, int n, int dummy = 0) {
  SPI.beginTransaction(slow); digitalWrite(cs, LOW); SPI.transfer(reg | 0x80);
  while (dummy--) SPI.transfer(0); for (int i = 0; i < n; i++) out[i] = SPI.transfer(0);
  digitalWrite(cs, HIGH); SPI.endTransaction();
}
void put(int cs, uint8_t reg, uint8_t value) { digitalWrite(cs, LOW); SPI.transfer(reg & 0x7f); SPI.transfer(value); digitalWrite(cs, HIGH); }
int who(int cs, uint8_t reg, int dummy = 0) { uint8_t v; take(cs, reg, &v, 1, dummy); return v; }
void setup() {
  Serial.begin(115200); SPI.begin(); Wire.begin();
  for (int cs : {5, 6, 7}) { pinMode(cs, OUTPUT); digitalWrite(cs, HIGH); }
  int found = 0; for (int a = 8; a < 120; a++) { Wire.beginTransmission(a); found += !Wire.endTransmission(); }
#ifdef SECOND
  Serial.printf("ids %02X %02X %02X i2c %d\n", who(5, 0x00, 1), who(6, 0x00), who(7, 0x00, 1), found);
#else
  put(7, 0x37, 0x03); put(7, 0x36, 0x40); delay(50); uint8_t p[3]; take(7, 0x20, p, 3);
  Serial.printf("ids %02X %02X i2c %d pa %ld\n", who(5, 0x75), who(7, 0x01), found, (long)(p[2] << 16 | p[1] << 8 | p[0]) / 64);
#endif
}
void loop() { delay(10); }
"""
FLASH = r"""
#include <SPI.h>
int mode;
void open(uint8_t op) { digitalWrite(8, LOW); SPI.transfer(op); }
void at(uint8_t op, uint32_t a) { open(op); SPI.transfer(a >> 16); SPI.transfer(a >> 8); SPI.transfer(a); }
void shut() { digitalWrite(8, HIGH); }
void ready() { for (;;) { open(5); uint8_t s = SPI.transfer(0); shut(); if (!(s & 1)) return; delay(1); } }
void enable() { open(6); shut(); }
void write(uint32_t a, const char *t) { enable(); at(2, a); for (; *t; t++) SPI.transfer(*t); shut(); if (mode != 2) ready(); }
void show(uint32_t a) { ready(); char t[9] = {}; at(3, a); for (int i = 0; i < 8; i++) t[i] = SPI.transfer(0); shut(); Serial.printf("[%s] ", t); }
void setup() {
  Serial.begin(115200); analogReadResolution(12); mode = (int)round(analogRead(14) * 3.3 / 4096 * 5);
  pinMode(8, OUTPUT); shut(); SPI.begin();
  open(0x9f); int id = SPI.transfer(0) << 16; id |= SPI.transfer(0) << 8; id |= SPI.transfer(0); shut(); Serial.printf("id %06X ", id);
  show(0x1000); uint32_t t = millis(); enable(); at(0x20, 0x1000); shut(); ready(); Serial.printf("erase %lu ms ", millis() - t);
  write(0x1000, "ABCDEFGH"); if (mode) write(0x1000, "########"); show(0x1000); Serial.println();
}
void loop() { delay(10); }
"""


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class SpiDeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        builds = {
            "sensors": (SENSORS, SensorPair()),
            "second": ("#define SECOND\n" + SENSORS, SensorPair("bmi088", "bmp388")),
            "flash": (FLASH, SensorPair()),
        }

        def build(name):
            text, pair = builds[name]
            code = cls.root / name
            code.mkdir()
            (code / f"{name}.ino").write_text(text, encoding="utf-8")
            target = cls.root / f"{name}-build"
            return target, build_sketch(code, target, COMPILER, "teensy41", pair)

        with ThreadPoolExecutor(3) as pool:
            cls.builds = dict(zip(builds, pool.map(build, builds), strict=True))

    def run_board(self, name, mcu, cut=False):
        log = self.root / f"{name}.txt"
        when = datetime(2026, 1, 1, tzinfo=UTC)
        with Board(*self.builds[name], mcu, log, when) as board:
            for seq in range(400):
                reply = board.exchange(
                    seq,
                    3,
                    (90000, 0, 0, 1, 0, 0, 0),
                    (0,) * 6,
                    (1, 0, 0, 0),
                    cut=cut and seq == 150,
                )
        return reply.modules, log.read_text("utf-8", "replace")

    def test_sensors_answer_on_the_bus_that_the_user_chose(self):
        chosen = {"imu_cs_pin": 5, "gyro_cs_pin": 6, "baro_cs_pin": 7, "radios": []}
        _, text = self.run_board("second", settings("a", 0, **chosen))
        self.assertIn("ids 1E 0F 50 i2c 0", text)
        _, text = self.run_board("sensors", settings("a", 0, **chosen))
        self.assertRegex(text, r"ids 71 50 i2c \d pa 9000\d")
        _, text = self.run_board("sensors", settings("a", 0, radios=[]))
        self.assertRegex(text, r"ids FF FF i2c [45] ")

    def test_a_flash_chip_must_be_erased_and_takes_its_time(self):
        mcu = settings("a", 0, flash_cs_pin=8, radios=[])
        modules, text = self.run_board("flash", mcu, cut=True)
        first, again = text.split("---- reboot ----")
        self.assertRegex(first, r"id EF4018 \[\xff*[^A]*\] erase 4\d ms \[ABCDEFGH\]")
        self.assertIn("[ABCDEFGH] erase", again)  # It keeps its data without power.
        self.assertEqual(judge_modules(modules, mcu), [])
        self.assertIn("SPI 플래시에", describe_modules(modules, mcu)[0])
        for mode, issue in ((1, "flash_unerased"), (2, "flash_ignored")):
            with self.subTest(issue):
                mcu = settings("a", mode, flash_cs_pin=8, radios=[])
                modules, _ = self.run_board("flash", mcu)
                self.assertEqual(judge_modules(modules, mcu), [issue])

    def test_refuses_sensors_that_have_no_spi(self):
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        mcu = settings("a", 0, deploy_pins=[40], imu_cs_pin=5)
        for model, message in (("mpu-6050", "MPU6050"), ("bmi088", "BMI088")):
            parts = {
                name: {"preset_id": model} for name in ("accelerometer", "gyroscope")
            }
            data = design.model_dump(mode="json")
            data["flight"]["sensors"] = parts
            with self.subTest(model), self.assertRaisesRegex(ValueError, message):
                _check_pins(mcu, RocketDesign.model_validate_json(json.dumps(data)))


if __name__ == "__main__":
    unittest.main()
