"""Two boards on the air. One build plays both sides, and each wiring sets the radios."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from app.avionics.firmware import FirmwareTests, prepare_design, run_link_test
from app.avionics.firmware_sensors import SensorPair
from app.avionics.labels import ISSUES
from app.avionics.radio_link import Air, ground_offset
from app.avionics.schematic import apply_ground_circuit, read_circuit
from app.avionics.sketch import (
    Board,
    build_sketch,
    describe_link,
    judge_link,
)
from app.avionics.toolchain import find_compiler
from app.schemas import GroundStation, RocketDesign
from app.schemas.firmware import Mcu, McuSettings

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
COMPILER = find_compiler()
# The armed board is the rocket. The voltage on pin 14 chooses the protocol.
SERIAL = r"""
int mode = 0, count = 0; bool rocket = false; uint32_t last = 0;
const uint8_t TO[8] = {0x00, 0x13, 0xA2, 0x00, 0xBB, 0xBB, 0xBB, 0xBB};
void api(const char *text) {
  uint8_t body[64] = {0x10, 1}; size_t n = 14 + strlen(text);
  memcpy(body + 2, TO, 8); body[10] = 0xFF; body[11] = 0xFE; memcpy(body + 14, text, strlen(text));
  uint8_t sum = 0xFF; for (size_t i = 0; i < n; i++) sum -= body[i];
  Serial7.write(0x7E); Serial7.write(uint8_t(n >> 8)); Serial7.write(uint8_t(n));
  Serial7.write(body, n); Serial7.write(sum);
}
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); analogReadResolution(12);
  mode = (int)round(analogRead(14) * 3.3 / 4096 * 5); rocket = !digitalRead(23);
  Serial7.begin(mode == 3 ? 115200 : 9600);
  if (mode == 4) {
    delay(1100); Serial7.print("+++"); delay(1200);
    Serial7.print("ATSH,SL,ID\r"); Serial7.print("ATCN\r"); delay(50);
  }
  if (mode == 3) { Serial7.print(rocket ? "AT+ADDRESS=2\r\n" : "AT+ADDRESS=9\r\n"); delay(100); }
}
void loop() {
  while (Serial7.available()) {
    int c = Serial7.read();
    if (mode == 2) Serial.printf("%02X ", c); else Serial.write(c);
  }
  if (rocket && millis() - last >= 200) {
    last = millis(); char text[24]; snprintf(text, sizeof text, "alt%d\n", count++);
    if (mode == 1) { Serial7.write(uint8_t(0)); Serial7.write(uint8_t(5)); Serial7.write(uint8_t(20)); }
    if (mode == 2) api(text);
    else if (mode == 3) Serial7.printf("AT+SEND=9,%d,%s\r\n", (int)strlen(text) - 1, String(text).substring(0, strlen(text) - 1).c_str());
    else Serial7.print(text);
  }
  delay(2);
}
"""
WIRELESS = r"""
#include <WiFi.h>
#include <WiFiUdp.h>
#include <esp_now.h>
#include <esp_wifi.h>
int mode = 0; bool rocket = false; uint32_t last = 0, n = 0; WiFiUDP udp;
uint8_t to[6] = {0x24, 0x0A, 0xC4, 0xBB, 0xBB, 0xBB};
volatile int acked = 0, failed = 0;
void sent(const uint8_t *, esp_now_send_status_t s) { if (s == ESP_NOW_SEND_SUCCESS) acked++; else failed++; }
void got(const uint8_t *mac, const uint8_t *data, int size) { Serial.printf("NOW %02X %.*s\n", mac[5], size, data); }
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); analogReadResolution(12);
  mode = (int)round(analogRead(4) * 3.3 / 4096 * 5); rocket = !digitalRead(23);
  if (mode == 2) {
    if (rocket) { WiFi.softAP("ROCKET", "12345678"); Serial.println(WiFi.softAPIP()); }
    else {
      WiFi.begin("ROCKET", "12345678");
      while (WiFi.status() != WL_CONNECTED && millis() < 3000) delay(50);
      Serial.printf("wifi %d ", WiFi.status()); Serial.println(WiFi.localIP());
    }
    udp.begin(4210); return;
  }
  WiFi.mode(WIFI_STA); Serial.println(WiFi.macAddress());
  if (mode == 1 && !rocket) esp_wifi_set_channel(6, WIFI_SECOND_CHAN_NONE);
  esp_now_init(); esp_now_register_send_cb(sent); esp_now_register_recv_cb(got);
  esp_now_peer_info_t peer = {}; memcpy(peer.peer_addr, to, 6); esp_now_add_peer(&peer);
}
void loop() {
  if (rocket && millis() - last >= 200) {
    last = millis(); char text[24]; int size = snprintf(text, sizeof text, "alt%u", n++);
    if (mode == 2) { udp.beginPacket("192.168.4.255", 4210); udp.write((uint8_t *)text, size); udp.endPacket(); }
    else esp_now_send(to, (uint8_t *)text, size);
    if (n == 15) Serial.printf("acks %d fails %d\n", acked, failed);
  }
  if (mode == 2 && !rocket) {
    int size = udp.parsePacket();
    if (size > 0) { char text[32] = {}; udp.read(text, 31); Serial.printf("UDP %s\n", text); }
  }
  delay(2);
}
"""
PLACE = SimpleNamespace(latitude=35.5, longitude=129.2, elevation=10.0)


def settings(letter, mode, board="teensy41", radio=None, **changes):
    esp = board != "teensy41"
    values = {
        "id": letter * 32,
        "name": letter,
        "site": "rocket" if letter == "a" else "ground",
        "board": board,
        "arm_pin": 23,
        "battery_pins": [4 if esp else 14],
        "battery_divider": 5,
        "battery_v": mode,
        "radios": [] if esp else [{"serial": 7, **(radio or {})}],
    }
    return McuSettings.model_validate({**values, **changes})


def pair(mode, both=None, rocket=None, ground=None, **options):
    """Settings of the rocket and the ground station, and the distance in m."""
    both = both or {}
    return (
        settings("a", mode, radio={**both, **(rocket or {})}, **options),
        settings("b", mode, radio={**both, **(ground or {})}, **options),
    )


XBEE = {"model": "xbee3pro"}
AIMED = {"destination": "0013A200BBBBBBBB"}
LINKS = {
    # name: (build, settings, distance m, expected issues)
    "ebyte": ("serial", pair(0), 100, []),
    "ebyte_channel": ("serial", pair(0, ground={"channel": 30}), 100, ["link_channel"]),
    "ebyte_rate": ("serial", pair(0, ground={"air_rate": 9600}), 100, ["link_rate"]),
    "ebyte_address": ("serial", pair(0, ground={"address": 7}), 100, ["link_address"]),
    "ebyte_monitor": ("serial", pair(0, ground={"address": 0xFFFF}), 100, []),
    "ebyte_key": ("serial", pair(0, ground={"key": 77}), 100, ["link_key"]),
    "ebyte_net": (
        "serial",
        pair(0, {"model": "e22"}, ground={"network": 3}),
        100,
        ["link_network"],
    ),
    "ebyte_far": ("serial", pair(0), 90000, ["link_out_of_range"]),
    "ebyte_fixed": (
        "serial",
        pair(1, {"fixed": True}, ground={"address": 5, "channel": 20}),
        100,
        [],
    ),
    "ebyte_fixed_other": (
        "serial",
        pair(1, {"fixed": True}, ground={"address": 6, "channel": 20}),
        100,
        ["link_address"],
    ),
    "families": (
        "serial",
        pair(0, ground={"model": "e22"}),
        100,
        ["link_family"],
    ),
    "speed": ("serial", pair(0, ground={"baud": 19200}), 100, ["link_baud"]),
    "hc12": ("serial", pair(0, {"model": "hc12"}), 100, []),
    "sik_net": (
        "serial",
        pair(0, {"model": "sik", "network": 9}, ground={"network": 25}),
        100,
        ["link_network"],
    ),
    "xbee": ("serial", pair(4, XBEE, AIMED), 100, []),
    "xbee_other": (
        "serial",
        pair(0, XBEE, {"destination": "0013A200CCCCCCCC"}),
        100,
        ["link_address"],
    ),
    "xbee_all": ("serial", pair(0, XBEE, {"destination": f"{0xFFFF:016X}"}), 100, []),
    "xbee_pan": (
        "serial",
        pair(0, XBEE, AIMED, {"network": 0x1234}),
        100,
        ["link_network"],
    ),
    "xbee_api": (
        "serial",
        pair(2, XBEE | {"api": 1}, ground={"output": 0}),
        100,
        [],
    ),
    "xbee_long": (
        "serial",
        pair(2, XBEE | {"api": 1}, {"address": 0xFFFE}, {"output": 0}),
        100,
        [],
    ),
    "rylr": (
        "serial",
        pair(3, {"model": "rylr998", "baud": 115200}),
        100,
        [],
    ),
    "espnow": ("wireless", pair(0, board="esp32s3"), 100, []),
    "espnow_mac": (
        "wireless",
        (
            settings("a", 0, "esp32s3"),
            settings("b", 0, "esp32s3", mac="24:0A:C4:11:22:33"),
        ),
        100,
        ["link_address"],
    ),
    "espnow_channel": (
        "wireless",
        pair(1, board="esp32s3"),
        100,
        ["link_channel"],
    ),
    "udp": ("wireless", pair(2, board="esp32s3"), 50, []),
}


class SettingsTests(unittest.TestCase):
    def test_addresses_follow_the_identifier_until_the_user_sets_them(self):
        mcu = settings("b", 0, radio=XBEE)
        self.assertEqual(mcu.base_mac, "24:0A:C4:BB:BB:BB")
        self.assertEqual(mcu.radio_serial(0), "0013A200BBBBBBBB")
        own = settings("b", 0, radio=XBEE | {"serial_number": "0013A20041000000"})
        self.assertEqual(own.radio_serial(0), "0013A20041000000")

    def test_refuses_addresses_that_a_module_cannot_hold(self):
        for changes in (
            {"model": "e220", "network": 3},
            {"model": "e220", "channel": 81},
            {"model": "e32", "key": 5},
            {"model": "hc12", "address": 5},
            {"model": "sik", "network": 500},
            {"model": "xbee3", "channel": 27},
            {"model": "xbee3", "serial_number": "13A2"},
            {"model": "e220", "air_rate": 300},
        ):
            with self.subTest(changes), self.assertRaises(ValueError):
                settings("a", 0, radio=changes)
        for mac in ("24:0A:C4:BB:BB", "25:0A:C4:BB:BB:BB"):
            with self.subTest(mac), self.assertRaises(ValueError):
                settings("a", 0, "esp32", mac=mac)

    def test_the_station_lies_where_its_coordinates_say(self):
        station = GroundStation(latitude=35.501, longitude=129.2, elevation_m=25)
        east, north, up = ground_offset(station, PLACE)
        self.assertAlmostEqual(east, 0, places=6)
        self.assertAlmostEqual(north, 111.2, delta=0.3)
        self.assertEqual(up, 15)

    def test_a_pin_map_gives_the_ground_station_its_own_circuit(self):
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ground.csv"
            path.write_text(
                "핀 (ESP32),신호명,연결 모듈\nD16,RX2,XBee\nD17,TX2,XBee\n", "utf-8"
            )
            circuit = read_circuit(path)
            path.write_text("핀 (ESP32 C3),신호명,모듈\nD1,RX2,XBee\n", "utf-8")
            self.assertNotIn("ESP32", [p.model for p in read_circuit(path).parts])
        self.assertEqual([p.model for p in circuit.parts], ["ESP32", "XBee"])
        with self.assertRaisesRegex(ValueError, "지상국을 먼저"):
            apply_ground_circuit(design, circuit)
        design.ground_station = GroundStation(latitude=0, longitude=0)
        updated = apply_ground_circuit(design, circuit)
        self.assertEqual(updated.ground_station.circuit, circuit)
        self.assertIsNone(updated.circuit)
        again = RocketDesign.model_validate_json(updated.model_dump_json())
        self.assertEqual(again.ground_station, updated.ground_station)

    def test_a_ground_station_needs_a_place_and_a_rocket(self):
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        self.assertNotIn("ground_station", design.model_dump())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            code = root / "code"
            code.mkdir()
            (code / "code.ino").write_text("void setup(){}\nvoid loop(){}\n")
            tests = FirmwareTests(root / "firmware", root / "libraries")
            tests.save(settings("b", 0))
            tests.choose("b" * 32, code)
            with self.assertRaisesRegex(ValueError, "로켓 MCU를 고르세요"):
                tests.run("b" * 32, design)
            if COMPILER:
                rocket = Mcu(settings=settings("a", 0, deploy_pins=[40]))
                with self.assertRaisesRegex(ValueError, "지상국 위치"):
                    run_link_test(code, design, settings("b", 0), root / "out", rocket)


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class LinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        design = RocketDesign.model_validate_json(
            (EXAMPLES / "design.json").read_bytes()
        )
        cls.design = prepare_design(design)
        sensors = SensorPair.from_suite(cls.design.flight.sensors)

        def build(item):
            name, board, text = item
            code = cls.root / name
            code.mkdir()
            (code / f"{name}.ino").write_text(text, encoding="utf-8")
            target = cls.root / f"{name}-build"
            return name, (target, build_sketch(code, target, COMPILER, board, sensors))

        with ThreadPoolExecutor(4) as pool:
            cls.builds = dict(
                pool.map(
                    build,
                    (("serial", "teensy41", SERIAL), ("wireless", "esp32s3", WIRELESS)),
                )
            )
            cls.links = dict(zip(LINKS, pool.map(cls.talk, LINKS), strict=True))

    @classmethod
    def talk(cls, name, seconds=5):
        """Both boards stand still, already launched from the first tick."""
        build, (rocket, ground), distance, _ = LINKS[name]
        station = GroundStation(
            latitude=PLACE.latitude + distance / 111195, longitude=PLACE.longitude
        )
        air = Air(station, PLACE)
        motion = (0, 0, PLACE.elevation, 0, 0, 0)
        logs = [cls.root / f"{name}-{side}.txt" for side in ("rocket", "ground")]
        when = datetime(2026, 1, 1, tzinfo=UTC)
        with (
            Board(*cls.builds[build], rocket, logs[0], when) as one,
            Board(*cls.builds[build], ground, logs[1], when) as two,
        ):
            for seq in range(seconds * 200):
                up, down = air.deliver(seq * 5000, seq / 200, motion)
                sample = (101325, 0, 0, 1, 0, 0, 0)
                still = (0,) * 6, (1, 0, 0, 0)
                first = one.exchange(seq, 3, sample, *still, up)
                second = two.exchange(seq, 2, sample, *still, down)
                air.send(first.frames, True)
                air.send(second.frames, False)
        result = {"modules": first.modules, "ground": second.modules, "air": air}
        return result, *(log.read_text("utf-8", "replace") for log in logs)

    def test_only_matching_settings_let_the_ground_station_hear(self):
        for name, (*_, expected) in LINKS.items():
            with self.subTest(name):
                found = judge_link(self.links[name][0])
                self.assertEqual(found, expected, describe_link(self.links[name][0]))
                self.assertLessEqual(set(found), set(ISSUES))

    def test_the_ground_code_reads_what_the_rocket_wrote(self):
        for name in ("ebyte", "ebyte_monitor", "ebyte_fixed", "hc12", "xbee_all"):
            with self.subTest(name):
                self.assertIn("alt3\nalt4\nalt5\n", self.links[name][2])
        self.assertIn("+RCV=2,4,alt5,", self.links["rylr"][2])
        self.assertIn("UDP alt9", self.links["udp"][2])
        self.assertIn("NOW AA alt9", self.links["espnow"][2])

    def test_an_xbee_names_its_address_and_confirms_each_frame(self):
        result, rocket, ground = self.links["xbee"]
        self.assertIn("13A200\nAAAAAAAA\n3332\n", rocket)
        self.assertIn("alt5\n", ground)
        self.assertGreater(result["modules"]["radios"][0]["acked"], 10)
        self.assertEqual(
            self.links["xbee_other"][0]["modules"]["radios"][0]["acked"], 0
        )
        _, rocket, ground = self.links["xbee_api"]
        self.assertRegex(rocket, "7E 00 07 8B 01 FF FE 00 00 00 ")
        # A sender with a short address MY hides its 64-bit one, as Digi documents.
        self.assertIn("90 FF FF FF FF FF FF FF FF 00 00 01 61", ground)
        ground = self.links["xbee_long"][2]
        self.assertIn("90 00 13 A2 00 AA AA AA AA FF FE 01 61", ground)

    def test_esp_now_reports_a_missing_receiver(self):
        self.assertRegex(
            self.links["espnow"][1], r"24:0A:C4:AA:AA:AA\s+acks 1\d fails 0"
        )
        self.assertRegex(self.links["espnow_mac"][1], r"acks 0 fails 1\d")

    def test_flies_the_rocket_and_the_ground_station_together(self):
        design = self.design.model_copy(deep=True)
        place = design.environment
        design.ground_station = GroundStation(
            latitude=place.latitude, longitude=place.longitude + 0.001
        )
        rocket = settings("a", 0, deploy_pins=[40])
        output = self.root / "report"
        result = run_link_test(
            self.root / "serial",
            design,
            settings("b", 0),
            output,
            Mcu(settings=rocket, folder=str(self.root / "serial")),
        )
        self.assertEqual([case.name for case in result.cases], ["link"])
        self.assertTrue(result.cases[0].passed, result)
        self.assertIn("alt", result.serial_text)
        self.assertIn("지상국이 받음", result.modules[0])
        page = (output / "index.html").read_text("utf-8")
        self.assertIn("동쪽 111 m, 북쪽 0 m", page)
        for name in ("radio.csv", "link.serial.txt", "link.csv"):
            self.assertGreater((output / name).stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
