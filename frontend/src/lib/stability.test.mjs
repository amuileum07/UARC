import assert from "node:assert/strict";
import test from "node:test";
import { marginText, stabilityIssue } from "./stability.ts";

const report = (status, first, last = first, includes_motor = true) => ({
  status,
  includes_motor,
  ignition: { margin_calibers: first },
  burnout: { margin_calibers: last },
  minimum_margin_calibers: first,
});

test("only a sound margin is silent", () => {
  const issue = (stability, stability_error = "") =>
    stabilityIssue({ stability, stability_error });
  assert.equal(issue(report("stable", 2.1)), "");
  assert.match(issue(report("marginal", 0.4)), /0\.40 cal/);
  assert.match(issue(report("unstable", -1.2)), /불안정.*-1\.20 cal/);
  assert.match(issue(report("undefined", null)), /공력면/);
  assert.match(issue(null, "ValueError: thrust"), /ValueError: thrust/);
  assert.equal(stabilityIssue(undefined), "");
});

test("the margin covers the burn only when a motor is fitted", () => {
  assert.equal(marginText(report("stable", 2, 2.5)), "2.00 → 2.50 cal");
  assert.equal(marginText(report("stable", 2, 2, false)), "2.00 cal");
  assert.equal(marginText(report("undefined", null)), "—");
});
