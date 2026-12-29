"""Web pages, HTTP and Bluetooth between two boards, and with the simulated phone."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from test_radio_link import COMPILER, PLACE, settings

from app.avionics.bench_build import CompileError
from app.avionics.firmware_sensors import SensorPair
from app.avionics.labels import ISSUES
from app.avionics.radio_link import Air
from app.avionics.sketch import (
    Board,
    build_sketch,
    describe_modules,
    judge_link,
    judge_modules,
)
from app.schemas import GroundStation

# In every sketch the armed board is the rocket.
WEB = r"""
#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <ESPmDNS.h>
#include <LittleFS.h>
WebServer server(80); WiFiServer raw(5000); WiFiClient line;
int mode = 0, n = 0; bool rocket = false; uint32_t last = 0;
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); analogReadResolution(12);
  mode = (int)round(analogRead(4) * 3.3 / 4096 * 5); rocket = !digitalRead(23);
  if (rocket) {
    WiFi.onEvent([](WiFiEvent_t e) { Serial.printf("event %d\n", (int)e); });
    WiFi.softAP("ROCKET", "12345678"); MDNS.begin("rocket"); LittleFS.begin();
    File f = LittleFS.open("/log.csv", "w"); for (int i = 0; i < 600; i++) f.printf("%d,%d\n", i, i * i); f.close();
    server.on("/", [] { server.send(200, "text/html", "<h1>UARC " + String(millis()) + "</h1>"); });
    server.on("/data", HTTP_GET, [] { server.send(200, "application/json", "{\"n\":" + String(n++) + ",\"q\":\"" + server.arg("q") + "\"}"); });
    server.on("/cmd", HTTP_POST, [] { Serial.printf("cmd %s plain %s\n", server.arg("arm").c_str(), server.arg("plain").c_str()); server.sendHeader("X-Mark", "7"); server.send(201, "text/plain", "ok"); });
    server.on("/chunk", [] { server.setContentLength(CONTENT_LENGTH_UNKNOWN); server.send(200, "text/plain", ""); for (int i = 0; i < 3; i++) server.sendContent("part" + String(i)); });
    server.on("/secret", [] { if (!server.authenticate("a", "b")) return server.requestAuthentication(); server.send(200, "text/plain", "in"); });
    server.serveStatic("/files", LittleFS, "/"); server.begin(); raw.begin();
  } else {
    WiFi.begin("ROCKET", "12345678"); while (WiFi.status() != WL_CONNECTED && millis() < 3000) delay(50);
    Serial.println(WiFi.localIP()); 
    auto get = [](const char *url) { HTTPClient h; uint32_t at = millis(); h.begin(url); int c = h.GET(); String s = c > 0 ? h.getString() : HTTPClient::errorToString(c); Serial.printf("%s %d %d %s (%lu ms)\n", url, c, s.length(), s.substring(0, 40).c_str(), millis() - at); h.end(); };
    get("http://192.168.4.1/"); get("http://192.168.4.1/data?q=a%20b"); get("http://rocket.local/files/log.csv"); get("http://192.168.4.1/none"); get("http://192.168.4.1:81/"); get("http://192.168.4.1/chunk"); get("http://192.168.4.1/secret"); get("https://example.com/");
    HTTPClient h; h.begin("http://192.168.4.1/cmd"); const char *k[] = {"X-Mark"}; h.collectHeaders(k, 1); h.addHeader("Content-Type", "application/x-www-form-urlencoded"); Serial.printf("post %d", h.POST("arm=1&x=2")); Serial.printf(" %s\n", h.header("X-Mark").c_str()); h.end();
    h.begin("http://192.168.4.1/cmd"); h.addHeader("Content-Type", "application/json"); Serial.printf("post %d\n", h.POST("{\"arm\":0}")); h.end();
    h.setAuthorization("a", "b"); h.begin("http://192.168.4.1/secret"); h.setAuthorization("a", "b"); Serial.printf("auth %d\n", h.GET()); h.end();
    Serial.printf("tcp %d\n", line.connect("192.168.4.1", 5000));
  }
}
void loop() {
  if (rocket) {
    server.handleClient();
    if (!line) { line = raw.available(); if (line) Serial.printf("client %s\n", line.remoteIP().toString().c_str()); }
    if (line && millis() - last >= 200) { last = millis(); line.printf("alt%d\n", n++); }
    while (line.available()) Serial.write(line.read());
  } else { while (line.available()) { String s = line.readStringUntil('\n'); Serial.println(s); if (s == "alt12") { line.println("bye"); line.stop(); Serial.println("stopped"); } } delay(2); }
}
"""
ASYNC = r"""
#include <WiFi.h>
#include <AsyncTCP.h>
#include <ESPAsyncWebServer.h>
AsyncWebServer server(80); AsyncWebSocket ws("/ws"); const char page[] PROGMEM = R"(<h1>%NAME%</h1> 50% done)";
String fill(const String &v) { return v == "NAME" ? String("UARC") : String(); }
void setup() {
  Serial.begin(115200); WiFi.mode(WIFI_STA); WiFi.begin("phone", "12345678");
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println(WiFi.localIP());
  server.on("/", HTTP_GET, [](AsyncWebServerRequest *r) { Serial.printf("hit %d\n", (int)uxTaskGetNumberOfTasks()); r->send_P(200, "text/html", page, fill); });
  server.onNotFound([](AsyncWebServerRequest *r) { r->send(404, "text/plain", "none"); }); server.addHandler(&ws); server.begin();
}
void loop() { ws.textAll("x"); ws.cleanupClients(); delay(100); }
"""
BLE = r"""
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>
#define SERVICE_UUID "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
#define TX_UUID "beb5483e-36e1-4688-b7f5-ea07361b26a8"
#define RX_UUID "beb5483e-36e1-4688-b7f5-ea07361b26a9"
BLEServer *pServer = NULL; BLECharacteristic *tx = NULL; bool deviceConnected = false; bool oldDeviceConnected = false; bool rocket; int n = 0;
class MyServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *pServer) { deviceConnected = true; Serial.println("connect"); };
  void onDisconnect(BLEServer *pServer) { deviceConnected = false; Serial.println("disconnect"); }
};
class MyCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *c) { String v = c->getValue(); if (v.length() > 0) { Serial.print("got "); for (int i = 0; i < v.length(); i++) Serial.print(v[i]); Serial.println(); } }
};
static BLEAdvertisedDevice *myDevice; static boolean doConnect = false; static BLERemoteCharacteristic *remote, *cmd; static BLEUUID serviceUUID(SERVICE_UUID);
class Found : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice d) { Serial.print("found "); Serial.println(d.toString().c_str());
    if (d.haveServiceUUID() && d.isAdvertisingService(serviceUUID)) { BLEDevice::getScan()->stop(); myDevice = new BLEAdvertisedDevice(d); doConnect = true; } }
};
static void notifyCallback(BLERemoteCharacteristic *c, uint8_t *d, size_t len, bool isNotify) { Serial.printf("N %.*s\n", (int)len, (char *)d); }
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); rocket = !digitalRead(23);
  if (rocket) {
    BLEDevice::init("UARC rocket"); pServer = BLEDevice::createServer(); pServer->setCallbacks(new MyServerCallbacks());
    BLEService *s = pServer->createService(SERVICE_UUID);
    tx = s->createCharacteristic(TX_UUID, BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY | BLECharacteristic::PROPERTY_INDICATE); tx->addDescriptor(new BLE2902());
    BLECharacteristic *rx = s->createCharacteristic(RX_UUID, BLECharacteristic::PROPERTY_WRITE); rx->setCallbacks(new MyCallbacks()); s->start();
    BLEAdvertising *a = BLEDevice::getAdvertising(); a->addServiceUUID(SERVICE_UUID); a->setScanResponse(false); a->setMinPreferred(0x0); BLEDevice::startAdvertising();
  } else {
    BLEDevice::init(""); BLEScan *p = BLEDevice::getScan(); p->setAdvertisedDeviceCallbacks(new Found()); p->setInterval(1349); p->setWindow(449); p->setActiveScan(true); p->start(2, false);
    if (doConnect) { BLEClient *c = BLEDevice::createClient(); Serial.printf("connect %d\n", c->connect(myDevice)); c->setMTU(517);
      BLERemoteService *rs = c->getService(serviceUUID); if (!rs) { Serial.println("no service"); return; }
      remote = rs->getCharacteristic(TX_UUID); cmd = rs->getCharacteristic(RX_UUID);
      if (remote->canRead()) { String v = remote->readValue(); Serial.printf("read %s\n", v.c_str()); }
      if (remote->canNotify()) remote->registerForNotify(notifyCallback); Serial.printf("write %d\n", cmd->writeValue("ARM", true)); }
  }
}
void loop() {
  if (!rocket) { delay(10); return; }
  if (deviceConnected) { char t[64]; snprintf(t, 64, "alt=%d,velocity=12.5,state=BOOST", n++); tx->setValue(t); tx->notify(); delay(100); }
  if (!deviceConnected && oldDeviceConnected) { delay(500); pServer->startAdvertising(); oldDeviceConnected = deviceConnected; }
  if (deviceConnected && !oldDeviceConnected) oldDeviceConnected = deviceConnected;
}
"""
NIMBLE = r"""
#include <NimBLEDevice.h>
bool rocket; NimBLECharacteristic *tx; NimBLEServer *srv; int n = 0; const NimBLEAdvertisedDevice *dev = nullptr; NimBLERemoteCharacteristic *rc;
class S : public NimBLEServerCallbacks { void onConnect(NimBLEServer *s, NimBLEConnInfo &i) override { Serial.printf("connect %s\n", i.getAddress().toString().c_str()); s->updateConnParams(i.getConnHandle(), 24, 48, 0, 180); }
  void onDisconnect(NimBLEServer *s, NimBLEConnInfo &i, int reason) override { Serial.printf("gone %d\n", reason); NimBLEDevice::startAdvertising(); } void onMTUChange(uint16_t m, NimBLEConnInfo &) override { Serial.printf("mtu %u\n", m); } };
class C : public NimBLECharacteristicCallbacks { void onWrite(NimBLECharacteristic *c, NimBLEConnInfo &) override { std::string v = c->getValue(); Serial.printf("got %s\n", v.c_str()); } void onSubscribe(NimBLECharacteristic *, NimBLEConnInfo &, uint16_t v) override { Serial.printf("sub %u\n", v); } };
class Scan : public NimBLEScanCallbacks { void onResult(const NimBLEAdvertisedDevice *d) override { if (d->isAdvertisingService(NimBLEUUID("DEAD"))) { NimBLEDevice::getScan()->stop(); dev = new NimBLEAdvertisedDevice(*d); } } void onScanEnd(const NimBLEScanResults &r, int) override { Serial.printf("end %d\n", r.getCount()); } };
void setup() {
  Serial.begin(115200); pinMode(23, INPUT_PULLUP); rocket = !digitalRead(23); NimBLEDevice::init("Nim"); NimBLEDevice::setPower(9);
  if (rocket) { srv = NimBLEDevice::createServer(); srv->setCallbacks(new S()); auto *s = srv->createService("DEAD"); tx = s->createCharacteristic("BEEF", NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY); auto *r = s->createCharacteristic("BEE0", NIMBLE_PROPERTY::WRITE); static C c; r->setCallbacks(&c); tx->setCallbacks(&c); s->start(); auto *a = NimBLEDevice::getAdvertising(); a->setName("Nim"); a->addServiceUUID(s->getUUID()); a->enableScanResponse(true); a->start(); }
  else { auto *s = NimBLEDevice::getScan(); s->setScanCallbacks(new Scan(), false); s->setActiveScan(true); s->start(5000, false, true); }
}
void loop() {
  if (rocket) { if (srv->getConnectedCount()) { tx->setValue(++n * 0.5f); tx->notify(); } delay(100); return; }
  if (dev && !rc) { auto *c = NimBLEDevice::createClient(); if (c->connect(dev)) { auto *s = c->getService("DEAD"); rc = s->getCharacteristic("BEEF"); rc->subscribe(true, [](NimBLERemoteCharacteristic *, uint8_t *d, size_t len, bool) { float f; memcpy(&f, d, 4); Serial.printf("v %.1f\n", f); }); s->getCharacteristic("BEE0")->writeValue("GO"); } }
  delay(10);
}
"""
SPP = r"""
#include "BluetoothSerial.h"
#if !defined(CONFIG_BT_ENABLED) || !defined(CONFIG_BLUEDROID_ENABLED)
#error Bluetooth is not enabled!
#endif
#if !defined(CONFIG_BT_SPP_ENABLED)
#error Serial Bluetooth not available
#endif
BluetoothSerial SerialBT; bool rocket; int n = 0; uint32_t last = 0;
void cb(esp_spp_cb_event_t e, esp_spp_cb_param_t *p) { Serial.printf("spp %d\n", (int)e); }
void setup() { Serial.begin(115200); pinMode(23, INPUT_PULLUP); rocket = !digitalRead(23); SerialBT.register_callback(cb);
  if (rocket) SerialBT.begin("ROCKET"); else { SerialBT.begin("GROUND", true); Serial.printf("connect %d\n", SerialBT.connect("ROCKET")); SerialBT.println("hello"); } }
void loop() { if (rocket && millis() - last > 200) { last = millis(); if (SerialBT.hasClient()) SerialBT.printf("alt%d\n", n++); } while (SerialBT.available()) Serial.write(SerialBT.read()); delay(5); }
"""
BUILDS = {
    "web": ("esp32s3", WEB),
    "async": ("esp32s3", ASYNC),
    "ble": ("esp32s3", BLE),
    "nimble": ("esp32s3", NIMBLE),
    "spp": ("esp32", SPP),
}
FLIGHTS = {
    # name: (build, settings of the rocket, seconds, height m, share of lost frames)
    "web": ("web", {}, 7, 0, 0),
    "web_loss": ("web", {}, 15, 0, 17),
    "web_phone": ("web", {"phone": "web", "phone_path": "/data?q=1"}, 6, 0, 0),
    "web_missing": ("web", {"phone": "web", "phone_path": "/nothing"}, 6, 0, 0),
    "web_high": ("web", {"phone": "web"}, 6, 500, 0),
    "async": ("async", {"phone": "web"}, 7, 0, 0),
    "ble": ("ble", {}, 5, 0, 0),
    "ble_phone": ("ble", {"phone": "ble", "phone_text": "ARM"}, 5, 0, 0),
    "nimble": ("nimble", {}, 4, 0, 0),
    "nimble_phone": ("nimble", {"phone": "ble", "phone_text": "ARM"}, 4, 0, 0),
    "spp": ("spp", {}, 4, 0, 0),
    "spp_phone": ("spp", {"phone": "spp", "phone_text": "ARM"}, 4, 0, 0),
}


@unittest.skipUnless(COMPILER, "requires a C++ compiler")
class WirelessAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)

        def build(name):
            board, text = BUILDS[name]
            code = cls.root / name
            code.mkdir()
            (code / f"{name}.ino").write_text(text, encoding="utf-8")
            target = cls.root / f"{name}-build"
            return target, build_sketch(code, target, COMPILER, board, SensorPair())

        with ThreadPoolExecutor(4) as pool:
            cls.builds = dict(zip(BUILDS, pool.map(build, BUILDS), strict=True))
            cls.flights = dict(zip(FLIGHTS, pool.map(cls.fly, FLIGHTS), strict=True))

    @classmethod
    def fly(cls, name):
        build, options, seconds, height, loss = FLIGHTS[name]
        board = BUILDS[build][0]
        # A phone replaces the ground station, which is then out of reach.
        distance = 90000 if options else 30
        station = GroundStation(
            latitude=PLACE.latitude + distance / 111195, longitude=PLACE.longitude
        )
        air = Air(station, PLACE)
        rocket = settings("a", 0, board, **options)
        logs = [cls.root / f"{name}-{side}.txt" for side in ("rocket", "ground")]
        when = datetime(2026, 1, 1, tzinfo=UTC)
        with (
            Board(*cls.builds[build], rocket, logs[0], when, linked=True) as one,
            Board(*cls.builds[build], settings("b", 0, board), logs[1], when) as two,
        ):
            for seq in range(seconds * 200):
                up = height if seq else 0
                motion = (0, 0, PLACE.elevation + up, 0, 0, 0)
                heard = air.deliver(seq * 5000, seq / 200, motion)
                if loss and seq % loss == 0:
                    heard = [], []
                sample = (101325, 0, 0, 1, 0, 0, 0)
                place = (0, 0, float(up), 0.0, 0.0, 0.0), (1, 0, 0, 0)
                first = one.exchange(seq, 3, sample, *place, heard[0])
                second = two.exchange(seq, 2, sample, *place, heard[1])
                air.send(first.frames, True)
                air.send(second.frames, False)
        result = {"modules": first.modules, "ground": second.modules, "air": air}
        texts = [log.read_text("utf-8", "replace") for log in logs]
        return result, *texts, rocket

    def test_a_ground_station_reads_web_pages_and_a_tcp_stream(self):
        # TCP repeats what is lost on air, so the pages arrive whole.
        for name in ("web", "web_loss"):
            with self.subTest(name):
                result, rocket, ground, _ = self.flights[name]
                self.assertEqual(judge_link(result), [])
                got = sum(radio["heard"] for radio in result["ground"]["radios"])
                self.assertEqual(got < result["air"].down.sent, name == "web_loss")
                for line in (
                    'q=a%20b 200 17 {"n":0,"q":"a b"}',
                    "rocket.local/files/log.csv 200 6027 0,0\n1,1\n",
                    "/none 404 16 Not found: /none",
                    "/chunk 200 15 part0part1part2",
                    "/secret 401 0",
                    "example.com/ -1 18 connection refused",
                    "post 201 7\npost 201\nauth 200\ntcp 1\n",
                    "alt11\nalt12\nstopped",
                ):
                    self.assertIn(line, ground)
                self.assertIn('cmd 1 plain \ncmd  plain {"arm":0}\n', rocket)
                self.assertIn("event 10\nevent 12\n", rocket)
                self.assertIn("client 192.168.4.2\n", rocket)
                self.assertIn("bye", rocket)

    def test_a_phone_opens_the_web_page_beside_the_pad(self):
        result, text, _, mcu = self.flights["web_phone"]
        self.assertGreaterEqual(result["modules"]["phone"]["heard"], 2)
        self.assertRegex(text, r"phone: GET /data\?q=1 -> 200, 1\d bytes")
        self.assertNotIn("phone_silent", judge_modules(result["modules"], mcu))
        text = " ".join(describe_modules(result["modules"], mcu))
        self.assertIn("가상 휴대폰: 웹페이지를", text)
        result, text, _, mcu = self.flights["web_missing"]
        self.assertIn("phone: GET /nothing -> 404", text)
        self.assertEqual(judge_modules(result["modules"], mcu), ["phone_refused"])
        result, _, _, mcu = self.flights["web_high"]
        self.assertEqual(judge_modules(result["modules"], mcu), ["phone_not_joined"])
        # A board that is a station joins the phone's own network.
        result, text, *_ = self.flights["async"]
        self.assertIn("192.168.43.2\nhit 1\n", text)
        self.assertIn("phone: GET / -> 200, 22 bytes", text)
        self.assertGreaterEqual(result["modules"]["phone"]["heard"], 2)

    def test_bluetooth_low_energy_carries_notifications_and_writes(self):
        result, rocket, ground, _ = self.flights["ble"]
        self.assertEqual(judge_link(result), [])
        self.assertIn("connect\ngot ARM\n", rocket)
        self.assertIn("found Name: UARC rocket, Address: 24:0a:c4:aa:aa:ac", ground)
        self.assertIn(
            "connect 1\nread alt=0,velocity=12.5,state=BOOST\nwrite 1\n", ground
        )
        # Without setMTU() a notification holds 20 bytes.
        self.assertIn("N alt=5,velocity=12.5,\n", ground)
        self.assertIn("31 bytes was cut to 20", rocket)
        _, rocket, ground, _ = self.flights["nimble"]
        self.assertIn("mtu 255\nsub 1\ngot GO\n", rocket)
        self.assertIn("v 0.5\nv 1.0\nv 1.5\n", ground)

    def test_a_phone_connects_over_bluetooth(self):
        for name, seen in (
            ("ble_phone", "phone: first notification: alt=1,velocity"),
            ("nimble_phone", "phone: first notification: 00 00 00 3F"),
            ("spp_phone", "phone: first data: alt0"),
        ):
            with self.subTest(name):
                result, text, _, mcu = self.flights[name]
                self.assertIn(seen, text)
                self.assertIn("ARM", text.split(seen)[1])
                self.assertGreater(result["modules"]["phone"]["heard"], 10)
                self.assertEqual(judge_modules(result["modules"], mcu), [])

    def test_classic_bluetooth_is_a_serial_port_of_the_first_esp32(self):
        result, rocket, ground, _ = self.flights["spp"]
        self.assertEqual(judge_link(result), [])
        self.assertIn("hello", rocket)
        self.assertIn("connect 1\nalt0\nalt1\nalt2\n", ground)
        with self.assertRaisesRegex(CompileError, "only available for the ESP32"):
            build_sketch(
                self.root / "spp",
                self.root / "spp-s3",
                COMPILER,
                "esp32s3",
                SensorPair(),
            )
        with self.assertRaisesRegex(ValueError, "BLE만"):
            settings("a", 0, "esp32s3", phone="spp")

    def test_every_issue_has_a_name(self):
        for issue in ("phone_not_joined", "phone_refused", "phone_silent"):
            self.assertIn(issue, ISSUES)


if __name__ == "__main__":
    unittest.main()
