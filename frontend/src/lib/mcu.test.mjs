import assert from "node:assert/strict";
import test from "node:test";
import { newMcu, parsePins, schematicMcus } from "./mcu.ts";

const part = (reference, model, role = "board") => ({
  reference,
  model,
  role,
  signals: [],
});
const circuit = (parts, board_pins) => ({ parts, board_pins });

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
