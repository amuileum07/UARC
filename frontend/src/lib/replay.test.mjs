import assert from "node:assert/strict";
import { test } from "node:test";
import * as Cesium from "cesium";
import {
  flightPosition,
  lookFromBody,
  keepMapWithoutStars,
} from "../features/environment/cesiumScene.ts";
import {
  bracket,
  clipSeries,
  flightStages,
  replaySource,
  slerp,
} from "./replay.ts";

test("zoom clips a sparsely sampled graph at the window edges without extrapolation", () => {
  const samples = [
    { time: 0, y: 10 },
    { time: 10, y: 30 },
    { time: 20, y: 5 },
  ];
  assert.deepEqual(clipSeries(samples, 3, 4), [
    { time: 3, y: 16 },
    { time: 4, y: 18 },
  ]);
  assert.deepEqual(clipSeries(samples, 10, 50), samples.slice(1));
  assert.deepEqual(clipSeries(samples, 21, 25), []);
  assert.deepEqual(clipSeries(samples, 12, 12), [{ time: 12, y: 25 }]);
});

const design = {
  flight: { simulation_mode: "6 DOF" },
  motor: { burn_time: [0, 2] },
  components: [
    { component_type: "parachute", deployment: { name: "Main", lag: 0.5 } },
  ],
  environment: { latitude: 35, longitude: 129, elevation: 120 },
};
const summary = {
  start_time_s: 0,
  end_time_s: 10,
  apogee_time_s: 7,
  landed: true,
  max_speed_time_s: 2,
  max_q_time_s: 1.9,
  parachute_events: [{ name: "Main", trigger_time_s: 7 }],
};
const data = {
  columns: [
    "time_s",
    "x_m",
    "y_m",
    "z_asl_m",
    "vx_m_s",
    "vy_m_s",
    "vz_m_s",
    "e0",
    "e1",
    "e2",
    "e3",
    "angle_of_attack_deg",
    "airspeed_m_s",
    "ground_clearance_m",
  ],
  data: [
    [0, 0, 0, 120, 0, 0, 0, 1, 0, 0, 0, 90, 0, 3],
    [4, 8, 12, 200, 6, 8, 0, 0, 0, 1, 0, 4, 12, 77],
    [10, 12, 18, 125, 4, 3, -1, 0, 0, 1, 0, 30, 5, 0],
  ],
};
test("one interpolated frame supplies the map, readout and attitude at the requested time", () => {
  const replay = replaySource(design, summary, data);
  const frame = replay.sample(2);
  assert.equal(frame.values.time_s, 2);
  assert.equal(frame.values.x_m, 4);
  assert.equal(frame.values.z_asl_m, 160);
  assert.equal(frame.values.altitude_agl_m, 40);
  assert.equal(frame.values.ground_clearance_m, 40);
  assert.equal(frame.values.speed_m_s, 5);
  assert.equal(frame.values.airspeed_m_s, 6);
  assert.ok(Math.abs(frame.values.tilt_deg - 90) < 1e-7);
  assert.deepEqual(
    flightPosition(
      [new Cesium.Cartesian3(), new Cesium.Cartesian3(8, 12, 80)],
      frame.segment,
    ),
    new Cesium.Cartesian3(4, 6, 40),
  );
  assert.equal(replay.sample(0).values.angle_of_attack_deg, undefined);
  assert.equal(replay.sample(4).values.angle_of_attack_deg, 4);
  assert.equal(replay.sample(8).values.angle_of_attack_deg, undefined);
  assert.equal(replay.sample(10).values.ground_clearance_m, 0);
  assert.equal(replay.sample(10).values.altitude_agl_m, 5);
});
test("the body camera looks along rotated +Z, preserving the rocket's roll", () => {
  const launch = Cesium.Cartesian3.fromDegrees(0, 0);
  const point = Cesium.Cartesian3.fromDegrees(0, 0, 85);
  let view;
  const camera = {
    setView(v) {
      view = v;
    },
  };
  lookFromBody(
    camera,
    launch,
    point,
    replaySource(design, summary, data).sample(2).attitude,
  );
  assert.equal(view.destination, point);
  assert.ok(
    Cesium.Cartesian3.equalsEpsilon(
      view.orientation.direction,
      Cesium.Cartesian3.UNIT_Y,
      1e-8,
    ),
  );
  assert.ok(
    Cesium.Cartesian3.equalsEpsilon(
      view.orientation.up,
      Cesium.Cartesian3.UNIT_Z,
      1e-8,
    ),
  );
});
test("rotation follows the shortest arc across sign flips and rejects invalid quaternions", () => {
  const q = slerp([2, 0, 0, 0], [-1, 0, 0, 0], 0.5);
  assert.deepEqual(q, [1, 0, 0, 0]);
  assert.equal(slerp([0, 0, 0, 0], [1, 0, 0, 0], 0.1), null);
  assert.ok(
    Math.abs(Math.hypot(...slerp([1, 0, 0, 0], [0, 1, 0, 0], 0.35)) - 1) <
      1e-10,
  );
});
test("timeline separates trigger and inflation, respects saved times, and omits future events", () => {
  const stages = flightStages(design, summary);
  assert.deepEqual(stages.sections, [
    { start: 0, end: 2, phase: "power" },
    { start: 2, end: 7, phase: "coast" },
    { start: 7, end: 7.5, phase: "fall" },
    { start: 7.5, end: 10, phase: "canopy" },
  ]);
  assert.equal(stages.events.find((e) => e.kind === "maxQ").time, 1.9);
  const saved = flightStages(design, {
    ...summary,
    burn_end_time_s: 1.5,
    parachute_events: [{ name: "Main", trigger_time_s: 7, open_time_s: 8 }],
  });
  assert.equal(saved.phaseAt(1.6), "coast");
  assert.equal(saved.phaseAt(7.6), "fall");
  assert.equal(saved.phaseAt(8), "canopy");
  const early = flightStages(design, {
    ...summary,
    end_time_s: 1,
    landed: false,
    apogee_time_s: null,
  });
  assert.deepEqual(
    early.events.map((e) => e.kind),
    ["start", "end"],
  );
  assert.equal(early.phaseAt(1), "power");
});
test("incomplete and point-mass runs cannot invent measurements or orientation", () => {
  const old = {
    columns: data.columns.slice(0, 11),
    data: data.data.map((row) => row.slice(0, 11)),
  };
  const flat = replaySource(design, summary, old).sample(2);
  assert.equal(flat.values.mach, undefined);
  assert.equal(flat.values.ground_clearance_m, flat.values.altitude_agl_m);
  const terrain = replaySource(
    design,
    { ...summary, ground_model: "terrain" },
    old,
  ).sample(2);
  assert.equal(terrain.values.ground_clearance_m, undefined);
  const frame = replaySource(
    { ...design, flight: { simulation_mode: "3 DOF" } },
    summary,
    data,
  ).sample(4);
  assert.equal(frame.attitude, null);
  assert.equal(frame.values.tilt_deg, undefined);
  assert.equal(frame.values.e0, undefined);
  assert.equal(frame.values.angle_of_attack_deg, undefined);
  assert.equal(frame.values.speed_m_s, 10);
});
test("samples clamp to the flight interval, including duplicate and single timestamps", () => {
  const replay = replaySource(design, summary, data);
  assert.equal(replay.sample(-10).time, 0);
  assert.equal(replay.sample(30).time, 10);
  assert.deepEqual(bracket([0, 2, 2, 8], 2), {
    left: 1,
    right: 1,
    fraction: 0,
  });
  assert.deepEqual(bracket([0, 2, 2, 8], 5), {
    left: 2,
    right: 3,
    fraction: 0.5,
  });
  assert.deepEqual(bracket([2], 5), { left: 0, right: 0, fraction: 0 });
  assert.equal(
    replaySource(design, summary, { ...data, data: [] }).sample(0),
    null,
  );
});

test("a failed star image never stops the map and is loaded again twice", () => {
  const sky = Cesium.SkyBox.createEarthSkyBox();
  const frame = {
    mode: Cesium.SceneMode.SCENE3D,
    passes: { render: true },
    context: {},
  };
  // Cesium keeps an asynchronous load error and throws it from the next frame.
  const fail = () => {
    sky._sources = sky.sources;
    sky._hasError = true;
    sky._error = new Error("Request has failed.");
  };
  fail();
  assert.throws(() => sky.update(frame, false), /Request has failed/);

  let renders = 0;
  const errors = [];
  const scene = { skyBox: sky, requestRender: () => renders++ };
  keepMapWithoutStars(scene, (reason) => errors.push(reason.message));
  for (const [reloaded, total] of [
    [true, 1],
    [true, 2],
    [false, 2],
  ]) {
    fail();
    const before = sky.sources;
    assert.equal(sky.update(frame, false), undefined);
    assert.equal(sky.sources !== before, reloaded);
    assert.deepEqual(sky.sources, before);
    assert.equal(renders, total);
  }
  assert.equal(errors.length, 3);
  // The panel also works in views that have no star background.
  keepMapWithoutStars({ skyBox: undefined }, assert.fail);
});
