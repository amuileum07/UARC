import assert from "node:assert/strict";
import { test } from "node:test";
import { landingPlot, stageTrials, toggleSensor } from "./analysis.ts";
import { editDesign, placeLaunchSite } from "./edit.ts";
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

test("a pad observation expires when changing launch site or time", () => {
  const base = {
    environment: {
      latitude: 35,
      longitude: 129,
      datum: "WGS84",
      pad_wind: { east_m_s: 1, north_m_s: 0 },
    },
  };
  assert.equal(placeLaunchSite(base, 36, 129).environment.pad_wind, null);
  assert.equal(
    editDesign(base, ["environment", "date"], "2026-12-12").environment
      .pad_wind,
    null,
  );
  assert.equal(
    editDesign(base, ["environment", "pad_wind", "north_m_s"], 2).environment
      .pad_wind.north_m_s,
    2,
  );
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

test("joint landing circles and observed positions use one scale", () => {
  const region = {
    center_m: [30, 40],
    count: 20,
    radius50_m: 2,
    radius90_m: 5,
    radius95_m: 9,
  };
  const points = [
    { trial: 1, impact_x_m: 30, impact_y_m: 40 },
    { trial: 2, impact_x_m: 40, impact_y_m: 50 },
  ];
  const plot = landingPlot(points, region, [33, 44]);
  assert.deepEqual(
    plot.rings.map((r) => r.inside),
    [false, true, true],
  );
  assert.ok(
    Math.abs(
      Math.hypot(
        plot.observed.px - plot.rings[1].px,
        plot.observed.py - plot.rings[1].py,
      ) - plot.rings[1].radius,
    ) < 1e-8,
  );
  assert.equal(landingPlot(points, region).rings[0].inside, null);
  assert.equal(
    landingPlot(points, region, [3000, -3000]).observed.px <= 285,
    true,
  );
  assert.equal(fieldUnit("wind_transition_m"), "m");
  assert.equal(fieldUnit("upper_wind_std_m_s"), "m/s");
  assert.equal(fieldUnit("change_duration_s"), "s");
});

test("each stage plots its own landings and unopened parachutes", () => {
  const trials = [
    {
      trial: 1,
      impact_x_m: 9,
      impact_y_m: 9,
      stage_impacts_m: [
        [1, 2],
        [9, 9],
      ],
      unopened_parachutes: [2],
    },
    { trial: 2, impact_x_m: 8, impact_y_m: 8, stage_impacts_m: [null, [8, 8]] },
  ];
  const lower = stageTrials(trials, { order: 1, parachutes: [1] });
  assert.deepEqual(
    landingPlot(lower).points.map(({ x, y, unopened }) => [x, y, unopened]),
    [[1, 2, false]],
  );
  const upper = stageTrials(trials, { order: 2, parachutes: [2] });
  assert.deepEqual(
    landingPlot(upper).points.map(({ x, unopened }) => [x, unopened]),
    [
      [9, true],
      [8, false],
    ],
  );
});
