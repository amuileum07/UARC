import assert from "node:assert/strict";
import { test } from "node:test";
import { landingPlot } from "./analysis.ts";
import { fieldUnit } from "./forms.ts";
import { failureShare, ignitionRows, unopenedTrials } from "./ignition.ts";

const report = {
  wire_resistance_ohm: 0.1684,
  total_resistance_ohm: 1.3684,
  current_a: 5.4077,
  p05_current_a: 4.6,
  required_current_a: 1,
  spare_resistance_ohm: 6.0316,
  battery_terminal_v: 6.859,
  samples: 100000,
  failures: 0,
};

test("ignition results keep rare failures visible", () => {
  assert.equal(failureShare(report), "100,000번 중 0번");
  assert.equal(
    failureShare({ ...report, failures: 3 }),
    "100,000번 중 3번 (0.003%)",
  );
  assert.equal(
    failureShare({ ...report, failures: 12340 }),
    "100,000번 중 12,340번 (12.3%)",
  );
  assert.equal(ignitionRows(report)[0][1], "5.41 A");
  assert.equal(fieldUnit("connection_resistance_ohm"), "Ω");
  assert.equal(fieldUnit("battery_voltage_std_v"), "V");
  assert.equal(fieldUnit("required_current_a"), "A");
  assert.equal(fieldUnit("wire_length_m"), "m");
  assert.equal(fieldUnit("wire_awg"), "");
});

test("landing points mark flights with a parachute that never fired", () => {
  const trials = [
    { trial: 1, impact_x_m: 0, impact_y_m: 0 },
    { trial: 2, impact_x_m: 5, impact_y_m: 5, unopened_parachutes: [1] },
  ];
  assert.equal(unopenedTrials(trials), 1);
  assert.deepEqual(
    landingPlot(trials).points.map((p) => p.unopened),
    [false, true],
  );
});
