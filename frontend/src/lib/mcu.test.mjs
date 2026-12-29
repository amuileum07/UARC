import assert from "node:assert/strict";
import test from "node:test";
import {
  addMcuRadio,
  baseMac,
  chooseGps,
  chooseMcuRadio,
  freePort,
  newMcu,
  parseHex,
  parseMac,
  parsePins,
  schematicMcus,
  xbeeSerial,
} from "./mcu.ts";

const part = (reference, model, role = "board") => ({
  reference,
  model,
  role,
  signals: [],
});
const circuit = (parts, board_pins) => ({
  parts,
  board_pins,
  radios: [],
});

test("reads pin numbers with or without a prefix and rejects other text", () => {
  assert.deepEqual(parsePins("40, D39  gpio5"), [40, 39, 5]);
  assert.deepEqual(parsePins(" "), []);
  assert.equal(parsePins("40; A1"), null);
});

test("offers each schematic board once and keeps a pin map's roles", () => {
  const source = circuit(
    [part("U1", "Teensy 4.1"), part("U2", "BMP581", "barometer")],
    [
      { signal: "DFIRE1", pin: 40, role: "deploy" },
      { signal: "ARMING", pin: 23, role: "arm" },
      { signal: "LAUNCH", pin: 22, role: "launch" },
    ],
  );
  const [offer, ...rest] = schematicMcus(source, []);
  assert.equal(rest.length, 0);
  assert.equal(offer.board, "teensy41");
  assert.deepEqual(offer.deploy_pins, [40]);
  assert.equal(offer.arm_pin, 23);
  assert.equal(offer.launch_pin, 22);
  const saved = [{ settings: { ...offer, id: "0".repeat(32) } }];
  assert.deepEqual(schematicMcus(source, saved), []);
  assert.deepEqual(schematicMcus(null, []), []);
});

test("connects the GPS and LoRa ports that the pin map names", () => {
  const wired = (reference, model, role, signals) => ({
    ...part(reference, model, role),
    signals,
  });
  const parts = (board) => [
    part("Board", board),
    wired("a", "GPS", "gps", ["SCL", "SDA"]),
    wired("b", "Holybro M10 GPS", "gps", ["RX6", "TX6"]),
    wired("c", "XBee", "radio", ["RX7", "TX7"]),
    wired("d", "LoRa", "radio", ["RX8", "TX8"]),
  ];
  const ports = (board) => {
    const [offer] = schematicMcus(circuit(parts(board)), []);
    return [
      offer.gps_serial,
      ...offer.radios.map((r) => `${r.model}@${r.serial}`),
    ];
  };
  assert.deepEqual(ports("Teensy 4.1"), [6, "xbee3@7", "e220@8"]);
  assert.deepEqual(ports("Teensy 4.0"), [6, "xbee3@7"]);
  assert.deepEqual(ports("ESP32"), [null]);
});

test("connects the EBIMU, FRAM and battery pins of a pin map", () => {
  const parts = (...boards) => [
    ...boards.map((board, i) => part(`U${i}`, board)),
    { ...part("a", "EBIMU", "other"), signals: ["RX2", "TX2"] },
    { ...part("b", "FRAM", "other"), signals: ["SCL1", "SDA1"] },
  ];
  const pins = [
    { signal: "BATTPROBE2", pin: 14, role: "battery" },
    { signal: "BATTPROBE1", pin: 15, role: "battery" },
  ];
  const wired = (...boards) =>
    schematicMcus(circuit(parts(...boards), pins), []).map((offer) => [
      offer.imu_serial,
      offer.fram_address,
      offer.battery_pins,
    ]);
  assert.deepEqual(wired("Teensy 4.1"), [[2, 0x50, [14, 15]]]);
  assert.deepEqual(wired("Teensy 4.1", "ESP32"), [
    [null, null, []],
    [null, null, []],
  ]);
});

test("takes over the model and speed of the serial modules", () => {
  const [offer] = schematicMcus(
    circuit([
      part("Board", "Teensy 4.1"),
      { ...part("a", "NEO-M8N", "gps"), signals: ["RX1", "TX1"] },
      { ...part("b", "Holybro SiK V3", "radio"), signals: ["RX2", "TX2"] },
    ]),
    [],
  );
  assert.deepEqual([offer.gps_model, offer.gps_baud], ["m8n", 9600]);
  assert.deepEqual(offer.radios, [{ serial: 2, model: "sik", baud: 57600 }]);
  const pins = { m0_pin: 1, m1_pin: 2, aux_pin: 3 };
  const e22 = chooseMcuRadio(offer, { ...offer.radios[0], ...pins }, "e22");
  assert.deepEqual([e22.baud, e22.aux_pin], [9600, 3]);
  // An address of one module means nothing to another.
  assert.deepEqual(chooseMcuRadio(offer, { ...e22, network: 4 }, "hc12"), {
    serial: 2,
    model: "hc12",
    baud: 9600,
  });
  assert.equal(freePort({ ...offer, board: "teensy41" }), 3);
  assert.equal(chooseGps(offer, "m9n").gps_baud, 38400);
  assert.equal(chooseGps(offer, "constructor"), offer);
});

test("does not guess which of two boards a pin belongs to", () => {
  const offers = schematicMcus(
    circuit(
      [part("U1", "Teensy 4.1"), part("U7", "ESP32-S3")],
      [{ signal: "DFIRE1", pin: 40, role: "deploy" }],
    ),
    [],
  );
  assert.deepEqual(
    offers.map((o) => [o.board, o.deploy_pins]),
    [
      ["teensy41", []],
      ["esp32s3", []],
    ],
  );
});

test("numbers a second board of the same model", () => {
  const first = newMcu("a", "esp32s3", []);
  assert.equal(first.name, "ESP32-S3");
  assert.equal(
    newMcu("b", "esp32s3", [{ settings: first }]).name,
    "ESP32-S3 (2)",
  );
});

test("offers the ground station's board without the pins of a rocket", () => {
  const source = circuit(
    [part("Board", "ESP32")],
    [{ signal: "DFIRE1", pin: 4, role: "deploy" }],
  );
  const listed = [
    { settings: { id: "a", name: "R", board: "esp32", reference: "Board" } },
  ];
  assert.deepEqual(schematicMcus(source, listed), []);
  const [offer] = schematicMcus(source, listed, "ground");
  assert.deepEqual([offer.site, offer.deploy_pins], ["ground", []]);
});

test("reads radio addresses in their usual spellings", () => {
  const id = `12ab34cd${"0".repeat(24)}`;
  assert.equal(baseMac({ id }), "24:0A:C4:12:AB:34");
  assert.equal(baseMac({ id, mac: "24:0A:C4:00:00:01" }), "24:0A:C4:00:00:01");
  assert.equal(xbeeSerial(id, 1), "0013A2002AB34CD0");
  assert.equal(parseMac("24-0a-c4-12-ab-34"), "24:0A:C4:12:AB:34");
  // The lowest bit of the first byte marks a group, never one board.
  assert.equal(parseMac("25:0A:C4:12:AB:34"), null);
  assert.equal(parseMac("24:0A:C4:12"), null);
  assert.equal(parseHex("0013A200 41A2B3C4", 16), "0013A20041A2B3C4");
  assert.equal(parseHex("0xFFFF", 16), "000000000000FFFF");
  assert.equal(parseHex("XBee", 16), null);
});

test("connects a radio to the numbered port of an ESP32", () => {
  const xbee = { ...part("XBee", "XBee", "radio"), signals: ["RX2", "TX2"] };
  const wired = (board) =>
    schematicMcus(circuit([part("Board", board), xbee]), [], "ground")[0];
  assert.deepEqual(wired("ESP32").radios, [
    { serial: 2, model: "xbee3", baud: 9600 },
  ]);
  assert.deepEqual(wired("RP2040").radios, []);
});

test("gives a radio on the SPI bus pins instead of a port", () => {
  const board = { board: "esp32", deploy_pins: [5], gps_serial: 1 };
  const first = addMcuRadio(board);
  assert.deepEqual(first.radios, [{ serial: 2, model: "e220", baud: 9600 }]);
  const second = addMcuRadio(first);
  assert.equal(second.radios[1].model, "sx1276");
  assert.equal(second.radios[1].cs_pin, 4);
  assert.equal(second.radios[1].serial, undefined);
  const nrf = chooseMcuRadio(second, second.radios[1], "nrf24");
  assert.deepEqual([nrf.cs_pin, nrf.ce_pin], [4, 15]);
  assert.equal("reset_pin" in nrf, false);
  // No serial port is free, so the chip stays.
  assert.equal(
    chooseMcuRadio(second, second.radios[1], "hc12").model,
    "sx1276",
  );
  assert.equal(chooseMcuRadio(first, first.radios[0], "sx1262").cs_pin, 4);
});

test("reads the control pins of SPI chips from a pin map", () => {
  const spi = (reference, model, role) => ({
    ...part(reference, model, role),
    signals: ["MISO", "MOSI", "SCK"],
  });
  const pin = (n, role, of) => ({ signal: role, pin: n, role, part: of });
  const [offer] = schematicMcus(
    circuit(
      [
        part("Board", "Teensy 4.1"),
        spi("r", "RFM95W", "radio"),
        spi("n", "nRF24L01+", "other"),
        spi("s", "SX1262", "radio"),
        spi("i", "BMI088", "imu"),
        { ...part("b", "BMP390", "barometer"), signals: ["SCL", "SDA"] },
        spi("f", "W25Q128", "other"),
      ],
      [
        pin(10, "cs", "r"),
        pin(2, "irq", "r"),
        pin(3, "irq2", "r"),
        pin(4, "reset", "r"),
        pin(36, "cs", "n"),
        pin(5, "cs", "i"),
        pin(6, "cs", "i"),
        pin(7, "cs", "b"),
        pin(8, "cs", "f"),
      ],
    ),
    [],
  );
  assert.deepEqual(offer.radios, [
    { model: "sx1276", cs_pin: 10, irq_pin: 2, reset_pin: 4, irq2_pin: 3 },
  ]);
  assert.deepEqual(
    [
      offer.imu_cs_pin,
      offer.gyro_cs_pin,
      offer.baro_cs_pin,
      offer.flash_cs_pin,
    ],
    [5, 6, null, 8],
  );
});

test("takes over an XBee with Zigbee firmware", () => {
  const xbee = { ...part("x", "XBee", "radio"), signals: ["RX7", "TX7"] };
  const source = circuit([part("Board", "Teensy 4.1"), xbee]);
  source.radios = [{ kind: "xbee3-zigbee" }];
  assert.equal(schematicMcus(source, [])[0].radios[0].model, "xbee3zb");
});
