import assert from "node:assert/strict";
import { test } from "node:test";
import { landingPlot, toggleSensor } from "./analysis.ts";
import { editDesign } from "./edit.ts";
import { fieldUnit } from "./forms.ts";

test("sensor edits preserve other instruments and clear the last recorder", () => {
  const base = { flight: { heading: 15 }, environment: {} };
  const enabled = editDesign(
    base,
    ["flight", "sensors"],
    toggleSensor(undefined, "barometer", true),
  );
  const edited = editDesign(
    enabled,
    ["flight", "sensors", "barometer", "constant_bias"],
    -2,
  );
  const suite = toggleSensor(edited.flight.sensors, "gyroscope", true);
  assert.equal(suite.barometer.constant_bias, -2);
  assert.equal(suite.gyroscope.sampling_rate_hz, 100);
  assert.equal(enabled.flight.sensors.barometer.constant_bias, undefined);
  assert.equal(base.flight.sensors, undefined);
  const gyro = toggleSensor(suite, "barometer", false);
  assert.equal(toggleSensor(gyro, "gyroscope", false), null);
  assert.equal(
    toggleSensor({ barometer: { sampling_rate_hz: 25 } }, "gyroscope", true)
      .seed,
    0,
  );
  assert.equal(fieldUnit("mass_std_pct"), "%");
  assert.equal(fieldUnit("wind_north_std_m_s"), "m/s");
  assert.equal(fieldUnit("rail_angle_std_deg"), "°");
  assert.equal(fieldUnit("parachute_delay_std_s"), "s");
});

test("landing plot excludes missing events and keeps equal east/north scales", () => {
  const missing = { trial: 1, impact_x_m: null, impact_y_m: null };
  assert.equal(landingPlot([missing]), null);
  const origin = { trial: 2, impact_x_m: 0, impact_y_m: 0 };
  const single = landingPlot([origin]);
  assert.ok(single.north > single.south && single.east > single.west);
  const { points } = landingPlot([
    missing,
    { trial: 9, impact_x_m: Number.NaN, impact_y_m: 1 },
    origin,
    { trial: 3, impact_x_m: 10, impact_y_m: 10 },
  ]);
  assert.equal(points.length, 2);
  const [a, b] = points;
  assert.ok(a.px < b.px && a.py > b.py);
  assert.equal(b.px - a.px, a.py - b.py);
});
