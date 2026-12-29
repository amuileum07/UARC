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
  if (mode == 5) {
    Serial7.setTimeout(60); pinMode(2, OUTPUT); digitalWrite(2, LOW); delay(50);
    Serial7.print("AT+C021"); Serial.print(Serial7.readString()); Serial7.println(rocket ? "AT+B4800" : "AT+FU4"); Serial.print(Serial7.readString());
    Serial7.print("AT+B4800"); Serial.print(Serial7.readString()); Serial7.print("AT+FU3"); Serial.print(Serial7.readString());
    Serial7.print("AT+RX"); Serial.print(Serial7.readString());
    digitalWrite(2, HIGH); delay(100); Serial7.begin(4800);
  }
  if (mode == 6) { delay(1500); Serial7.print("+++"); delay(1200); Serial7.print("ATAI,CH,MY,NP,OP\r"); Serial7.print("ATCN\r"); delay(50); }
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
SPI_CHIPS = r"""
// Two short drivers with the register sequences of the LoRa and RF24 libraries.
#include <SPI.h>
int mode = 0, count = 0; bool rocket = false; uint32_t last = 0; volatile int raised = 0;
byte reg(byte a, byte v = 0) { SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0)); digitalWrite(10, LOW); SPI.transfer(a); byte r = SPI.transfer(v); digitalWrite(10, HIGH); SPI.endTransaction(); return r; }
void put(byte a, byte v) { reg(a | 0x80, v); }
void loraBegin() {
  digitalWrite(9, LOW); delay(10); digitalWrite(9, HIGH); delay(10);
  Serial.printf("version %02X\n", reg(0x42));
  put(1, 0x80); uint32_t f = ((uint64_t)868100000 << 19) / 32000000; put(6, f >> 16); put(7, f >> 8); put(8, f);
  put(0x0e, 0); put(0x0f, 0); put(0x26, 4); put(0x4d, 0x84); put(0x09, 0x80 | 15); put(1, 0x81);
}
void loraSend(const char *t) {
  put(1, 0x81); put(0x1d, reg(0x1d) & 0xfe); put(0x0d, 0); put(0x22, 0);
  for (const char *p = t; *p; p++) put(0, *p);
  put(0x22, strlen(t)); put(1, 0x83); while (!(reg(0x12) & 8)) yield(); put(0x12, 8);
}
int loraParse() {
  byte f = reg(0x12); put(0x12, f);
  if ((f & 0x40) && !(f & 0x20)) { int n = reg(0x13); put(0x0d, reg(0x10)); put(1, 0x81); return n; }
  if (reg(1) != 0x86) { put(0x0d, 0); put(1, 0x86); }
  return 0;
}
// SX1262: BUSY on pin 3 and DIO1 on pin 2.
void cmd(std::initializer_list<byte> c, byte *in = nullptr, int n = 0) {
  while (digitalRead(3)) {}
  digitalWrite(10, LOW); for (byte b : c) SPI.transfer(b); for (int i = 0; i < n; i++) in[i] = SPI.transfer(0); digitalWrite(10, HIGH);
}
void sxBegin() {
  digitalWrite(9, LOW); delay(1); digitalWrite(9, HIGH); delay(10);
  cmd({0x80, 0}); cmd({0x8a, 1}); uint32_t f = ((uint64_t)868100000 << 25) / 32000000; cmd({0x86, byte(f >> 24), byte(f >> 16), byte(f >> 8), byte(f)});
  cmd({0x95, 4, 7, 0, 1}); cmd({0x8e, 22, 4}); cmd({0x8f, 0, 128});
  cmd({0x8b, byte(rocket || mode == 5 ? 9 : 10), 4, 1, 0}); cmd({0x0d, 7, 0x40, 0x34, 0x44}); cmd({0x08, 0, 3, 0, 3, 0, 0, 0, 0});
}
void sxListen() { cmd({0x8c, 0, 8, 0, 255, 1, 0}); cmd({0x82, 255, 255, 255}); }
void sxSend(const char *t) {
  digitalWrite(10, LOW); SPI.transfer(0x0e); SPI.transfer(0); SPI.transfer(t, nullptr, strlen(t)); digitalWrite(10, HIGH);
  cmd({0x8c, 0, 8, 0, byte(strlen(t)), 1, 0}); raised = 0; cmd({0x83, 0, 0, 0}); while (!raised) yield(); cmd({2, 3, 255});
}
byte nrf(byte c, const void *out = nullptr, void *in = nullptr, int n = 0) {
  digitalWrite(10, LOW); byte s = SPI.transfer(c);
  for (int i = 0; i < n; i++) { byte r = SPI.transfer(out ? ((const byte *)out)[i] : 0xff); if (in) ((byte *)in)[i] = r; }
  digitalWrite(10, HIGH); return s;
}
void nset(byte a, byte v) { nrf(0x20 | a, &v, nullptr, 1); }
byte nget(byte a) { byte v; nrf(a, nullptr, &v, 1); return v; }
bool dynamic = false;
void nrfBegin() {
  digitalWrite(9, LOW); delay(5); nset(4, 0x5f); nset(6, 0x07); Serial.printf("aw %d\n", nget(3));
  nset(1, 0x3f); nset(2, 3); for (int i = 0; i < 6; i++) nset(0x11 + i, 32); nset(5, 76); nset(7, 0x70); nrf(0xe1); nrf(0xe2);
  dynamic = mode == 3; if (dynamic) { nset(0x1d, 6); nset(0x1c, 0x3f); }
  byte a[5] = {'1', 'N', 'o', 'd', 'e'};
  if (rocket) { nrf(0x2a, a, nullptr, 5); nrf(0x30, a, nullptr, 5); nset(0, 0x0e); } else { nrf(0x2b, a, nullptr, 5); nset(0, mode == 4 ? 0x0b : 0x0f); digitalWrite(9, HIGH); }
  delay(5);
}
bool nrfWrite(const char *t) {
  byte data[32] = {}; strcpy((char *)data, t); nrf(0xa0, data, nullptr, dynamic ? strlen(t) : 32);
  digitalWrite(9, HIGH); uint32_t at = millis(); while (!(nrf(0xff) & 0x30)) if (millis() - at > 95) { Serial.println("stuck"); break; }
  digitalWrite(9, LOW); byte s = nrf(0xff); nset(7, 0x70); if (s & 0x10) { nrf(0xe1); return false; } return true;
}
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); analogReadResolution(12);
  mode = (int)round(analogRead(14) * 3.3 / 4096 * 5); rocket = !digitalRead(23);
  pinMode(10, OUTPUT); digitalWrite(10, HIGH); pinMode(9, OUTPUT); SPI.begin();
  if (mode < 2) { loraBegin(); if (mode == 1 && !rocket) put(0x39, 0x34); } else if (mode < 5) nrfBegin(); else { pinMode(3, INPUT); sxBegin(); }
  pinMode(2, INPUT); attachInterrupt(digitalPinToInterrupt(2), [] { raised++; }, mode < 2 || mode > 4 ? RISING : FALLING);
  if (mode > 4 && !rocket) sxListen();
}
void loop() {
  if (rocket) {
    if (millis() - last < 100) return; last = millis();
    char t[24]; snprintf(t, sizeof t, "alt%d", count++);
    if (mode < 2) loraSend(t); else if (mode > 4) sxSend(t); else {
      bool ok = nrfWrite(t); Serial.printf("sent %d\n", ok);
      if (dynamic && !(nget(0x17) & 1)) { char in[33] = {}; byte n = nget(0x60); nrf(0x61, nullptr, in, n); Serial.printf("answer %s\n", in); }
    }
    return;
  }
  char t[33] = {}; int n = 0;
  if (mode < 2) { n = loraParse(); for (int i = 0; i < n && i < 32; i++) t[i] = reg(0); if (n) Serial.printf("got %s rssi %d irq %d\n", t, reg(0x1a) - 157, raised); }
  else if (mode > 4) {
    if (!raised) return delay(1);
    raised = 0; byte s[3]; cmd({0x13, 0}, s, 2); cmd({0x1e, s[1], 0}, (byte *)t, s[0]); byte p[3]; cmd({0x14, 0}, p, 3); cmd({2, 3, 255});
    Serial.printf("got %s rssi %d snr %d\n", t, -p[0] / 2, (int8_t)p[1] / 4);
  }
  else if (!(nget(0x17) & 1)) {
    n = dynamic ? nget(0x60) : 32; int pipe = nrf(0xff) >> 1 & 7; nrf(0x61, nullptr, t, n); nset(7, 0x40);
    Serial.printf("got %s pipe %d irq %d\n", t, pipe, raised);
    if (dynamic) { snprintf(t, sizeof t, "ok%d", count++); nrf(0xa9, t, nullptr, strlen(t)); }
  }
  delay(1);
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
    esp, radio = board != "teensy41", radio or {}
    spi = "cs_pin" in radio
    values = {
        "id": letter * 32,
        "name": letter,
        "site": "rocket" if letter == "a" else "ground",
        "board": board,
        "arm_pin": 23,
        "battery_pins": [4 if esp else 14],
        "battery_divider": 5,
        "battery_v": mode,
        "radios": [] if esp else [{**({} if spi else {"serial": 7}), **radio}],
    }
    return McuSettings.model_validate({**values, **changes})


def pair(mode, both=None, rocket=None, ground=None, **options):
    """Settings of the rocket and the ground station, and the distance in m."""
    both = both or {}
    return (
        settings("a", mode, radio={**both, **(rocket or {})}, **options),
        settings("b", mode, radio={**both, **(ground or {})}, **options),
    )


LORA = {"model": "sx1276", "cs_pin": 10, "irq_pin": 2, "reset_pin": 9}
SX1262 = LORA | {"model": "sx1262", "busy_pin": 3}
NRF24 = {"model": "nrf24", "cs_pin": 10, "irq_pin": 2, "ce_pin": 9}
XBEE = {"model": "xbee3pro"}
ZIGBEE = {"model": "xbee3prozb"}
FIRST = {"coordinator": True}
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
    "hc12_commands": ("serial", pair(5, {"model": "hc12", "m0_pin": 2}), 100, []),
    "hc12_channel": (
        "serial",
        pair(5, {"model": "hc12"}, {"m0_pin": 2}, {"m1_pin": 3}),
        100,
        # Without its SET pin the module sends the commands as data.
        ["link_channel", "link_no_uplink"],
    ),
    "zigbee": ("serial", pair(6, ZIGBEE, ground=FIRST), 100, []),
    "zigbee_api": (
        "serial",
        pair(2, ZIGBEE | {"api": 1}, rocket=FIRST | {"network": 7}),
        100,
        [],
    ),
    "zigbee_pan": (
        "serial",
        pair(0, ZIGBEE, {"network": 1}, FIRST | {"network": 2}),
        100,
        ["link_network"],
    ),
    "zigbee_key": ("serial", pair(0, ZIGBEE, {"key": 1}, FIRST), 100, ["link_key"]),
    "zigbee_alone": ("serial", pair(0, ZIGBEE), 100, ["link_rocket_asleep"]),
    "lora": ("spi", pair(0, LORA), 100, []),
    "lora_sync": ("spi", pair(1, LORA), 100, ["link_network"]),
    "lora_far": ("spi", pair(0, LORA), 90000, ["link_out_of_range"]),
    "sx1262": ("spi", pair(5, SX1262), 100, []),
    "sx1262_spread": ("spi", pair(6, SX1262), 100, ["link_rate"]),
    "nrf24": ("spi", pair(2, NRF24), 20, []),
    "nrf24_answer": ("spi", pair(3, NRF24), 20, []),
    "nrf24_crc": ("spi", pair(4, NRF24), 20, ["link_format"]),
    "nrf24_far": ("spi", pair(2, NRF24), 300, ["link_out_of_range"]),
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
            {"model": "sx1276"},
            {"model": "nrf24", "cs_pin": 10},
            {"model": "sx1262", "cs_pin": 10, "channel": 3},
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
                    (
                        ("serial", "teensy41", SERIAL),
                        ("spi", "teensy41", SPI_CHIPS),
                        ("wireless", "esp32s3", WIRELESS),
                    ),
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
            Board(*cls.builds[build], rocket, logs[0], when, linked=True) as one,
            Board(*cls.builds[build], ground, logs[1], when, linked=True) as two,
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

    def test_a_zigbee_module_joins_before_it_sends(self):
        _, rocket, ground = self.links["zigbee"]
        self.assertRegex(rocket, r"^OK\n0\n19\n[0-9A-F]{4}\n54\n[0-9A-F]+\nOK\n")
        self.assertRegex(ground, r"^OK\n0\n19\n0\n54\n")
        self.assertIn("alt5\n", ground)
        _, rocket, ground = self.links["zigbee_api"]
        # Not joined, then "coordinator started", then the first delivery.
        self.assertRegex(rocket, "8B 01 FF FD 00 22 00 .* 8A 06 .* 8B 01 .{5} 00 00 00")
        self.assertIn("90 00 13 A2 00 AA AA AA AA 00 00 01 61", ground)

    def test_an_hc12_takes_commands_only_with_its_set_pin_low(self):
        rocket = self.links["hc12_commands"][1]
        self.assertIn("OK+FU3\nOK+B4800\nOK+RC021\nOK+RP:+20dBm\n", rocket)
        self.assertNotIn("OK", self.links["hc12_channel"][2])

    def test_spi_radios_hand_over_each_packet_with_an_interrupt(self):
        self.assertRegex(self.links["lora"][2], r"got alt9 rssi -\d+ irq 10\n")
        self.assertRegex(self.links["sx1262"][2], r"got alt9 rssi -\d+ snr 12\n")
        self.assertIn("got alt9 pipe 1 irq 10\n", self.links["nrf24"][2])
        self.assertIn("sent 1\nanswer ok3\n", self.links["nrf24_answer"][1])
        self.assertNotIn("sent 1", self.links["nrf24_far"][1])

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
