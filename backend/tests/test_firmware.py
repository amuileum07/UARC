"""Microcontroller list, code recognition and sketch flights. Nothing is uploaded."""

import json
import shutil
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from pydantic import ValidationError

from app.avionics import sketch
from app.avionics.bench_build import CompileError
from app.avionics.firmware import FirmwareTests, code_kind, prepare_design, run_test
from app.avionics.firmware_sensors import SensorPair
from app.avionics.schematic import read_circuit
from app.avionics.toolchain import find_compiler
from app.bridge import DesktopBridge
from app.schemas import RocketDesign
from app.schemas.firmware import FirmwareResult, McuSettings

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
COMPILER = find_compiler()
BAROMETER_SKETCH = """
// Reads the BMP581 registers itself, so the test needs no library.
#include <EEPROM.h>
#include <Wire.h>
#include "pins.h"
float ground = 0, peak = -1000;
bool fired = false;

void setup() {
  Serial.begin(115200);
  pinMode(FIRE, OUTPUT);
  pinMode(ARM, INPUT_PULLUP);
  pinMode(WIRE, INPUT_PULLUP);
  Wire.begin();
  put(0x36, 0x40);
  put(0x37, 0x81 | (0x0f << 2));
  delay(200);
  if (digitalRead(WIRE)) {  // Already flying: the power failed for a moment.
    EEPROM.get(0, ground);
  } else {
    for (int i = 0; i < 20; i++) { ground += altitude() / 20; delay(20); }
    EEPROM.put(0, ground);
  }
  Serial.println("ready " + String(ground, 1));
}
void put(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(0x47); Wire.write(reg); Wire.write(value); Wire.endTransmission();
}
float altitude() {
  Wire.beginTransmission(0x47); Wire.write(0x20); Wire.endTransmission(false);
  static float last = 0;
  if (Wire.requestFrom(0x47, 3) != 3) return last;
  uint32_t raw = Wire.read(); raw |= Wire.read() << 8; raw |= Wire.read() << 16;
  return last = 44330.0 * (1.0 - pow(raw / 64.0 / 101325.0, 0.1903));
}
void loop() {
  float h = altitude() - ground;
  peak = max(peak, h);
  if (!fired && digitalRead(WIRE) && !digitalRead(ARM) && peak > 20 && h < peak - 2) {
    fired = true;
    digitalWrite(FIRE, HIGH);
  }
  delay(20);
}
"""


def settings(**changes):
    values = {
        "id": "a" * 32,
        "name": "Main",
        "board": "teensy41",
        "deploy_pins": [40],
        "arm_pin": 23,
        "launch_pin": 22,
    }
    return McuSettings.model_validate({**values, **changes})


def example():
    return RocketDesign.model_validate_json((EXAMPLES / "design.json").read_bytes())


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class SketchSourceTests(Folder):
    def test_declares_functions_before_their_first_use_and_keeps_line_numbers(self):
        text = (
            "#include <Wire.h>\n// void hidden() {\n"
            'const char *s = "void fake() {";\nstruct A { int f() { return 1; } };\n'
            "void setup() { helper(1); }\nstatic float helper(int a) { return a; }\n"
            "void loop() { if (true) { } }\nint later(int b = 2) { return b; }\n"
        )
        at, found = sketch.prototypes(text)
        self.assertEqual(text[at:].splitlines()[0], "void setup() { helper(1); }")
        self.assertEqual(
            found, ["void setup();", "static float helper(int a);", "void loop();"]
        )
        merged = sketch.merge_sketches([("code/a.ino", text), ("code/b.ino", "int z;")])
        self.assertIn('#line 5 "code/a.ino"\nvoid setup()', merged)
        self.assertIn('#line 1 "code/b.ino"\nint z;', merged)

    def test_recognises_arduino_and_platformio_folders_only(self):
        self.write("ino/ino.ino", "void setup() {}\nvoid loop() {}\n")
        self.write("ino/lib/Other/Other.cpp", "void setup() {}\n")
        self.write("pio/platformio.ini", "[env:teensy41]\nboard = teensy41\n")
        self.write("pio/src/main.cpp", "void setup() {}\nvoid loop() {}\n")
        self.write("none/readme.h", "// void setup() {} void loop() {}\n")
        self.assertEqual(code_kind(self.root / "ino"), "sketch")
        project = sketch.read_project(self.root / "pio")
        self.assertEqual([p.name for p in project.sources], ["main.cpp"])
        for name in ("none", "missing"):
            with self.subTest(name), self.assertRaises(ValueError):
                code_kind(self.root / name)

    def test_takes_plain_defines_of_the_matching_environment(self):
        self.write(
            "platformio.ini",
            "[env]\nbuild_flags = -DCOMMON\n[env:a]\nboard = esp32-s3-devkitc-1\n"
            "build_flags = -DWHO=2 -O3 -D UARC_X -D NAME=5 -lfoo\n"
            "[env:b]\nboard = teensy41\nbuild_flags =\n  -D FLIGHT=1 ; note\n",
        )
        self.assertEqual(
            sketch._defines(self.root, "esp32s3"), ["-DCOMMON", "-DWHO=2", "-DNAME=5"]
        )
        self.assertEqual(
            sketch._defines(self.root, "teensy41"), ["-DCOMMON", "-DFLIGHT=1"]
        )

    def test_names_a_missing_library_before_the_compiler_output(self):
        text = "code/a.ino:2:10: fatal error: TinyGPS++.h: No such file or directory\n"
        self.assertIn("TinyGPS++.h 라이브러리", sketch.explain(text, ["TinyGPS++.h"]))
        self.assertNotIn("라이브러리", sketch.explain(text, []))


class ListTests(Folder):
    def setUp(self):
        super().setUp()
        self.tests = FirmwareTests(self.root / "firmware", self.root / "libraries")

    def test_only_the_native_dialog_sets_a_code_folder(self):
        with self.assertRaises(ValidationError):
            settings(folder="C:/code")
        self.write("code/code.ino", "void setup() {}\nvoid loop() {}\n")
        bridge = DesktopBridge(library_dir=self.root / "libraries")
        listed = bridge.save_mcu(settings().model_dump_json())
        for changes, said in (
            (
                {"battery_pins": [14], "battery_divider": 1},
                r"^배터리 측정 핀에 7\.40 V",
            ),
            ({"imu_setup": "sor10"}, "^EBIMU에 저장한 설정은"),
            ({"gps_baud": 1}, "^입력한 값이 허용 범위를"),
        ):
            bad = json.dumps({**settings().model_dump(), **changes})
            with self.subTest(changes), self.assertRaisesRegex(Exception, said):
                bridge.save_mcu(bad)
        self.assertIsNone(listed["mcus"][0]["folder"])
        with (
            patch("webview.windows", [unittest.mock.Mock()], create=True) as windows,
        ):
            dialog = windows[0].create_file_dialog
            dialog.return_value = None
            self.assertIsNone(bridge.select_firmware_folder("a" * 32))
            dialog.return_value = (str(self.root / "code"),)
            chosen = bridge.select_firmware_folder("a" * 32)["mcus"][0]
        self.assertEqual(
            (chosen["code"], Path(chosen["folder"]).name), ("sketch", "code")
        )
        self.assertNotIn("folder", json.dumps(RocketDesign.model_json_schema()))

    def test_keeps_the_list_and_drops_a_result_that_no_longer_applies(self):
        self.write("code/code.ino", "void setup() {}\nvoid loop() {}\n")
        self.tests.save(settings())
        self.tests.choose("a" * 32, self.root / "code")
        entries = self.tests._load()
        done = FirmwareResult(state="passed", finished_at="2026-12-29T00:00:00+00:00")
        entries["a" * 32] = entries["a" * 32].model_copy(update={"result": done})
        self.tests._save(entries)
        self.tests.save(settings(name="Backup"))
        kept = self.tests.inventory().mcus[0]
        self.assertEqual((kept.settings.name, kept.result), ("Backup", done))
        self.tests.save(settings(name="Backup", deploy_pins=[39]))
        self.assertIsNone(self.tests.inventory().mcus[0].result)
        self.tests.remove("a" * 32)
        self.assertEqual(self.tests.inventory().mcus, [])
        self.assertTrue((self.root / "code/code.ino").is_file())

    def test_rejects_impossible_settings_and_unknown_entries(self):
        for changes in (
            {"deploy_pins": [40, 40]},
            {"arm_pin": 40},
            {"earliest_s": 3.0},
            {"id": "../x"},
            {"name": " "},
        ):
            with self.subTest(changes), self.assertRaises(ValidationError):
                settings(**changes)
        with self.assertRaisesRegex(ValueError, "29번"):
            self.tests.save(settings(board="pico"))
        for call in (self.tests.remove, self.tests.report_file):
            with self.assertRaises(ValueError):
                call("../../x")
        self.tests.save(settings())
        with self.assertRaisesRegex(ValueError, "코드 폴더"):
            self.tests.run("a" * 32, example())

    def test_a_pin_map_names_the_control_pins_of_spi_chips(self):
        path = self.write(
            "spi.csv",
            "Teensy 4.1,Net,Module,Module pin\n"
            "D10,LORA_CS,RFM95W,NSS (Pin 5)\n"
            "D2,G0,RFM95W,DIO0\n"
            "D3,LORA_RST,RFM95W,-\n"
            "D36,RADIO_CE,nRF24L01+,CE\n"
            "D37,FLASH_SEL,W25Q128,CS\n"
            "D38,SCS_TEST,-,-\n"
            "D11,MOSI,RFM95W,MOSI\n",
        )
        pins = read_circuit(path).board_pins
        self.assertEqual(
            [(p.pin, p.role, p.part) for p in pins],
            [
                (10, "cs", "RFM95W"),
                (2, "irq", "RFM95W"),
                (3, "reset", "RFM95W"),
                (36, "ce", "nRF24L01+"),
                (37, "cs", "W25Q128"),
            ],
        )

    def test_a_pin_map_names_the_recovery_pins(self):
        path = self.write(
            "pins.csv",
            "Pin (Teensy 4.1),Net,Module\nD22 (A8),LAUNCH,-\nD23 (A9),ARMING,-\n"
            "D40 (A16),DFIRE1,-\nD18 (SDA),SDA,BMP581\n",
        )
        circuit = read_circuit(path)
        self.assertEqual(
            [(p.signal, p.pin, p.role) for p in circuit.board_pins],
            [("LAUNCH", 22, "launch"), ("ARMING", 23, "arm"), ("DFIRE1", 40, "deploy")],
        )
        plain = read_circuit(EXAMPLES / "avionics-pinmap.csv")
        self.assertNotIn("board_pins", plain.model_dump())

    def test_prepares_one_complete_flight_of_the_design(self):
        design = example()
        design.flight.terminate_on_apogee = True
        ready = prepare_design(design)
        self.assertFalse(ready.flight.terminate_on_apogee)
        self.assertEqual(ready.flight.sensors.barometer.preset_id, "bmp581")
        self.assertTrue(design.flight.terminate_on_apogee)
        without = design.model_copy(deep=True)
        without.components = [
            c for c in without.components if c.component_type != "parachute"
        ]
        with self.assertRaisesRegex(ValueError, "0개"):
            prepare_design(without)


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class SketchFlightTests(Folder):
    def fly(self, code, **changes):
        self.write("rocket/rocket.ino", code)
        self.write("rocket/pins.h", "const int FIRE = 40, ARM = 23, WIRE = 22;\n")
        mcu = settings(**changes)
        output = self.root / "report"
        shutil.rmtree(output, ignore_errors=True)
        return run_test(self.root / "rocket", example(), mcu, output)

    def test_a_barometer_sketch_releases_after_the_peak_in_every_case(self):
        result = self.fly(BAROMETER_SKETCH)
        self.assertEqual(result.state, "passed", result)
        self.assertEqual(
            [case.name for case in result.cases],
            [
                *("nominal", "pad", "unarmed", "imu_gap", "baro_gap"),
                *("reboot_climb", "arm_flicker", "launch_flicker"),
            ],
        )
        self.assertTrue(0 < result.cases[0].offset_s < 2)
        self.assertTrue(result.serial_text.startswith("ready "))
        page = (self.root / "report/index.html").read_text("utf-8")
        self.assertIn("작동한 핀 40", page)

    def test_code_without_a_memory_fails_after_a_power_cut(self):
        forgetful = BAROMETER_SKETCH.replace("EEPROM.get(0, ground)", "delay(400)")
        self.assertNotEqual(forgetful, BAROMETER_SKETCH)
        forgetful = forgetful.replace("fired = true", "fired = peak = 1")
        result = self.fly(forgetful.replace("peak > 20", "peak > 20 && ground"))
        failed = {case.name: case.issues for case in result.cases if not case.passed}
        self.assertEqual(failed, {"reboot_climb": ["사출 신호 없음"]})

    def test_a_design_with_two_parachutes_needs_a_second_pin(self):
        design = example()
        first = next(c for c in design.components if c.component_type == "parachute")
        first.deployment.cd_s = 0.03
        second = first.model_copy(deep=True)
        second.id = second.name = second.deployment.name = "main"
        second.deployment.trigger = 40.0
        design.components.append(second)
        design = RocketDesign.model_validate_json(design.model_dump_json())
        self.write("rocket/pins.h", "const int FIRE = 40, ARM = 23, WIRE = 22;\n")
        code = BAROMETER_SKETCH.replace(
            "  delay(20);\n}\n",
            "  if (fired && h < 40) digitalWrite(41, HIGH);\n  delay(20);\n}\n",
        ).replace(
            "pinMode(FIRE, OUTPUT);", "pinMode(FIRE, OUTPUT); pinMode(41, OUTPUT);"
        )
        self.write("rocket/rocket.ino", code)
        folder = self.root / "rocket"
        with self.assertRaisesRegex(ValueError, "주 낙하산을 여는 핀"):
            run_test(folder, design, settings(), self.root / "none")
        with self.assertRaisesRegex(ValueError, "낙하산이 1개"):
            run_test(folder, example(), settings(main_pins=[41]), self.root / "one")

        def fly(item):
            name, text, changes = item
            source = self.root / name
            shutil.copytree(folder, source)
            (source / "rocket.ino").write_text(text, encoding="utf-8")
            return run_test(
                source,
                design,
                settings(main_pins=[41], **changes),
                self.root / f"{name}-report",
            )

        with ThreadPoolExecutor(2) as pool:
            good, low = pool.map(
                fly,
                (
                    ("good", code, {}),
                    ("low", code.replace("h < 40", "h < 15"), {"main_tolerance_m": 10}),
                ),
            )
        cases = {case.name: case for case in good.cases}
        self.assertAlmostEqual(cases["nominal"].main_height_m, 40, delta=3)
        self.assertEqual(cases["nominal"].issues, [])
        # The code reads its ground level back and opens both again.
        self.assertTrue(cases["reboot_descent"].passed, cases)
        self.assertEqual(
            low.cases[0].issues, ["주 낙하산 전개 고도가 허용 범위를 벗어남"]
        )

    def test_an_early_release_and_a_silent_sketch_fail(self):
        early = BAROMETER_SKETCH.replace("peak > 20 && h < peak - 2", "h > 20")
        result = self.fly(early)
        nominal = result.cases[0]
        self.assertEqual(nominal.issues, ["사출 시점이 허용 범위를 벗어남"])
        self.assertLess(nominal.offset_s, -0.5)
        silent = self.fly("void setup() {}\nvoid loop() { while (1) delay(5); }\n")
        self.assertIn("사출 신호 없음", silent.cases[0].issues)
        self.assertIn("센서를 한 번도 읽지 않음", silent.cases[0].issues)

    def test_a_sketch_that_ignores_a_failed_read_fails_only_the_sensor_gap(self):
        unchecked = BAROMETER_SKETCH.replace(
            " != 3) return last", "); if (false) return 0"
        )
        self.assertNotEqual(unchecked, BAROMETER_SKETCH)
        result = self.fly(unchecked)
        failed = {case.name: case.issues for case in result.cases if not case.passed}
        self.assertEqual(failed, {"baro_gap": ["사출 시점이 허용 범위를 벗어남"]})

    def test_the_separate_process_reports_and_cancels_without_leftovers(self):
        self.write("rocket/rocket.ino", BAROMETER_SKETCH)
        self.write("rocket/pins.h", "const int FIRE = 40, ARM = 23, WIRE = 22;\n")
        tests = FirmwareTests(self.root / "firmware", self.root / "libraries")
        tests.save(settings())
        tests.choose("a" * 32, self.root / "rocket")
        temporary = self.root / "temporary"
        temporary.mkdir()
        with patch("tempfile.tempdir", str(temporary)):
            run = Thread(target=tests.run, args=("a" * 32, example()))
            run.start()
            deadline = time.monotonic() + 60
            while not tests.status and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(tests.status, "1 · 기본 비행")
            self.assertEqual(tests.inventory().testing, "a" * 32)
            with self.assertRaisesRegex(ValueError, "진행 중"):
                tests.run("a" * 32, example())
            tests.cancel()
            run.join(20)
        self.assertFalse(run.is_alive())
        listed = tests.inventory()
        self.assertIsNone(listed.testing)
        self.assertEqual(listed.mcus[0].result.message, "시험을 취소했습니다.")
        self.assertEqual(list(temporary.iterdir()), [])

    def test_reports_code_that_hangs_or_does_not_compile(self):
        with self.assertRaisesRegex(RuntimeError, "2초"):
            self.fly(
                "void setup() { volatile int i = 0; while (1) i = i; }\nvoid loop() {}"
            )
        with self.assertRaisesRegex(CompileError, "code/rocket.ino:2:"):
            self.fly("void setup() {}\nvoid loop() { missing(); }\n")

    def test_timers_edges_and_board_libraries_follow_the_flight_clock(self):
        code = """
        #include <SD.h>
        #include <EEPROM.h>
        #include <Servo.h>
        IntervalTimer timer; Servo servo; volatile int ticks = 0; volatile uint32_t at = 0;
        elapsedMillis since;
        void setup() {
          Serial.begin(9600); servo.attach(40); servo.write(10);
          pinMode(22, INPUT_PULLUP);
          attachInterrupt(digitalPinToInterrupt(22), [] { at = millis(); }, RISING);
          timer.begin([] { ticks++; }, 1000);
          File f = SD.open("log.txt", FILE_WRITE); f.println("x"); f.close();
          EEPROM.put(0, 1.5f); float v; EEPROM.get(0, v);
          Serial.printf("%d %.1f\\n", SD.exists("log.txt"), v);
        }
        void loop() {
          if (at && since > 100) { since = 0; }
          if (at && millis() - at > 3000 && servo.read() == 10) {
            servo.write(100); Serial.println(ticks / 100);
          }
          delay(1);
        }
        """
        self.write("rocket/rocket.ino", code)
        target = self.root / "build"
        target.mkdir()
        identity = sketch.build_sketch(
            self.root / "rocket", target, COMPILER, "teensy41", SensorPair()
        )
        log = self.root / "serial.txt"
        config = prepare_design(example())
        from app.design import compile_design

        result, rows = sketch.run_case(
            "nominal",
            True,
            None,
            target,
            identity,
            compile_design(config)[0],
            settings(),
            log,
        )
        self.assertAlmostEqual(result["command_time_s"], 3.0, delta=0.02)
        self.assertEqual(rows[-1]["fired_pins"], 1)
        self.assertEqual(log.read_text().split(), ["1", "1.5", "130"])


if __name__ == "__main__":
    unittest.main()
