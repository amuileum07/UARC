import assert from "node:assert/strict";
import test from "node:test";
import {
  addModule,
  chooseRadio,
  MODULE_RATINGS,
  MODULES,
  removeModule,
} from "./modules.ts";

const pick = (model) => MODULES.find((m) => m.model === model);

test("lists modules without a schematic and removes the last one", () => {
  let circuit = addModule(null, pick("E220-900T22S"));
  circuit = addModule(circuit, pick("E220-900T22S"));
  circuit = addModule(circuit, pick("LM2596"));
  assert.equal(circuit.format, "manual");
  assert.deepEqual(
    circuit.parts.map((p) => p.reference),
    ["E220-900T22S", "E220-900T22S (2)", "LM2596"],
  );
  assert.deepEqual(
    circuit.radios.map((r) => r.kind),
    ["lora-e220"],
  );
  circuit = removeModule(circuit, "E220-900T22S");
  assert.equal(circuit.radios.length, 1);
  circuit = removeModule(circuit, "E220-900T22S (2)");
  assert.equal(circuit.radios.length, 0);
  assert.equal(removeModule(circuit, "LM2596"), null);
});

test("choosing one radio family keeps the other", () => {
  const circuit = {
    parts: [],
    radios: [{ kind: "lora-uart" }, { kind: "xbee3-zigbee" }],
  };
  assert.deepEqual(
    chooseRadio(circuit, "LoRa", "lora-e220").map((r) => r.kind),
    ["xbee3-zigbee", "lora-e220"],
  );
  assert.deepEqual(
    chooseRadio(circuit, "XBee", "").map((r) => r.kind),
    ["lora-uart"],
  );
});

test("every rating belongs to a module of the list", () => {
  for (const model of Object.keys(MODULE_RATINGS)) assert.ok(pick(model));
});
