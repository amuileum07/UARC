"""What counts as a recovery signal of a sketch, and when it is a correct one."""

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from test_firmware import COMPILER, example, settings

from app.avionics.firmware import prepare_design
from app.avionics.firmware_sensors import SensorPair
from app.avionics.sketch import Board, build_sketch, judge, run_case
from app.design import compile_design
from app.schemas import RocketDesign
from app.schemas.firmware import McuSettings

FLIGHT = """
#include <Wire.h>
uint32_t start = 0;
void setup() {
  pinMode(22, INPUT_PULLUP); pinMode(40, OUTPUT); pinMode(41, OUTPUT);
  Wire.begin();
}
void loop() {
  Wire.requestFrom(0x68, 1);
  if (!start && digitalRead(22)) start = millis();
  const uint32_t t = start ? millis() - start : 0;
  CODE
  delay(5);
}
"""
BOARD = """
#include <EEPROM.h>
TaskHandle_t sleeper; volatile int steps = 0;
void sleep(void *) { for (;;) { steps++; vTaskSuspend(NULL); } }
void setup() {
  Serial.begin(115200); EEPROM.begin(64);
  Serial.printf("kept %d %d\\n", EEPROM.read(0), EEPROM.read(1));
  EEPROM.write(0, 7); EEPROM.commit(); EEPROM.write(1, 8);
  Serial.printf("pins %d %d %d %d\\n", SS, MOSI, MISO, SCK);
  xTaskCreate(sleep, "s", 4096, NULL, 2, &sleeper);
  delay(100); Serial.printf("suspended %d\\n", steps);
  vTaskResume(sleeper); delay(20); Serial.printf("resumed %d\\n", steps);
  pinMode(25, OUTPUT); pinMode(26, OUTPUT);
  analogWrite(25, 1); delay(50); analogWrite(25, 0); analogWrite(26, 255);
}
void loop() { delay(10); }
"""


def two_parachutes() -> RocketDesign:
    design = example()
    first = next(c for c in design.components if c.component_type == "parachute")
    second = first.model_copy(deep=True)
    second.id = second.name = second.deployment.name = "main"
    second.deployment.trigger = 40.0
    design.components.append(second)
    return RocketDesign.model_validate_json(design.model_dump_json())


class JudgeTests(unittest.TestCase):
    def judge(self, fired=3.2, main=9.0, speed=-15.0, pins=3, **row):
        result = {
            "command_time_s": fired,
            "main_time_s": main,
            "main_height_m": 40.0,
            "main_speed_m_s": speed,
            "offset_s": 0.2,
            "stalled": 0,
            "restarts": 0,
            "rebooted_s": None,
            "flight": {"landed": True},
            "modules": {"imu_total": 0},
        }
        rows = [{"time_s": 10.0, "bus_reads": 5, "fired_pins": pins, **row}]
        return judge("imu_gap", result, rows, settings(main_pins=[41]), 40.0)

    def test_the_main_parachute_opens_after_the_first_one_and_while_falling(self):
        self.assertEqual(self.judge(), [])
        # The right height on the way up, and the right height before the drogue.
        self.assertEqual(self.judge(main=1.0, speed=60.0), ["main_early"])
        self.assertEqual(self.judge(fired=9.5), ["main_early"])

    def test_short_signals_and_signals_on_the_pad_are_named(self):
        self.assertEqual(self.judge(fired=None, pins=1), ["pulse_short"])
        self.assertEqual(self.judge(fired=None, pins=0), ["not_fired"])
        self.assertEqual(self.judge(main=None, pins=3), ["pulse_short"])
        self.assertEqual(self.judge(main=None, pins=1), ["main_not_fired"])
        self.assertEqual(self.judge(time_s=-1.0), ["fired_before_launch"])


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class SignalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def build(self, code, board):
        (self.root / "code").mkdir()
        (self.root / "code/code.ino").write_text(code, encoding="utf-8")
        target = self.root / "build"
        return target, build_sketch(
            self.root / "code", target, COMPILER, board, SensorPair()
        )

    def fly(self, code):
        mcu = settings(main_pins=[41], arm_pin=None)
        target, source = self.build(FLIGHT.replace("CODE", code), "teensy41")
        config, _ = compile_design(prepare_design(two_parachutes()))
        result, rows = run_case(
            "nominal", True, None, target, source, config, mcu, self.root / "log"
        )
        return judge("nominal", result, rows, mcu, 40.0), result

    def test_a_main_parachute_that_never_opens_is_a_result_and_not_an_error(self):
        issues, result = self.fly("if (t > 4000) digitalWrite(40, HIGH);")
        self.assertIn("main_not_fired", issues)
        self.assertTrue(result["flight"]["landed"])

    def test_a_pulse_of_a_microsecond_opens_nothing(self):
        issues, result = self.fly(
            "static bool once; if (t > 4000 && !once) { once = true;"
            " digitalWrite(40, HIGH); delayMicroseconds(1); digitalWrite(40, LOW); }"
        )
        self.assertIsNone(result["command_time_s"])
        self.assertEqual(issues, ["pulse_short"])

    def test_esp32_tasks_memory_pins_and_duty_cycles(self):
        target, source = self.build(BOARD, "esp32")
        mcu = McuSettings(id="a" * 32, name="A", board="esp32", deploy_pins=[25, 26])
        log = self.root / "log"
        still = (101325, 0, 0, 1, 0, 0, 0), (0,) * 6, (1, 0, 0, 0)
        with Board(target, source, mcu, log, datetime(2026, 1, 1, tzinfo=UTC)) as board:
            replies = [
                board.exchange(seq, 0, *still, cut=seq == 100) for seq in range(300)
            ]
        lines = log.read_text("utf-8").split("\n")
        self.assertEqual(
            [line for line in lines if line.startswith("kept")],
            ["kept 255 255", "kept 7 255"],
        )
        for line in ("pins 5 23 19 18", "suspended 1", "resumed 2"):
            self.assertIn(line, lines)
        # One part in 255 heats no igniter. Full duty does.
        self.assertEqual(replies[90].fired, 2)
        self.assertGreater(replies[90].pulse_us, 10_000)


if __name__ == "__main__":
    unittest.main()
