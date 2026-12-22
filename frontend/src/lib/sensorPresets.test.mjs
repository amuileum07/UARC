import assert from "node:assert/strict";
import { test } from "node:test";
import { editDesign } from "./edit.ts";
import {
  applySensorPreset,
  asAxes,
  pressureNoiseMode,
  sensorModified,
} from "./sensorPresets.ts";

const preset = {
  kind: "accelerometer",
  settings: {
    preset_id: "test",
    sampling_rate_hz: 200,
    noise_density: [0.001, 0.001, 0.002],
    noise_bandwidth_hz: 100,
    constant_bias: 0,
    noise_rms: null,
  },
};

test("selection and restore keep the mount and never edit the catalogue", () => {
  const custom = { sampling_rate_hz: 5, constant_bias: 3, position_m: -0.12 };
  const applied = applySensorPreset(custom, preset);
  assert.deepEqual(applied, { ...preset.settings, position_m: -0.12 });
  assert.equal(sensorModified(applied, preset), false);
  const changed = structuredClone(applied);
  changed.noise_density[2] = 0.006;
  assert.equal(sensorModified(changed, preset), true);
  assert.equal(preset.settings.noise_density[2], 0.002);
  assert.deepEqual(applySensorPreset(changed, preset), applied);
  assert.deepEqual(applySensorPreset(changed), { ...changed, preset_id: null });
  assert.equal(custom.constant_bias, 3);
});

test("axis, bias, bandwidth and rate overrides are independent of other instruments", () => {
  const applied = applySensorPreset({ sampling_rate_hz: 5 }, preset);
  const original = {
    flight: {
      sensors: {
        accelerometer: applied,
        gyroscope: { sampling_rate_hz: 100 },
        seed: 9,
      },
    },
  };
  for (const change of [
    { sampling_rate_hz: 99 },
    { noise_bandwidth_hz: null },
    { noise_density: 0 },
    { constant_bias: [-0.1, 0, 0.1] },
  ]) {
    const next = editDesign(original, ["flight", "sensors", "accelerometer"], {
      ...applied,
      ...change,
    });
    assert.equal(
      sensorModified(next.flight.sensors.accelerometer, preset),
      true,
    );
    assert.equal(
      next.flight.sensors.gyroscope,
      original.flight.sensors.gyroscope,
    );
    assert.equal(next.flight.sensors.seed, 9);
  }
  const shared = asAxes(0);
  assert.deepEqual(shared, [0, 0, 0]);
  assert.equal(
    sensorModified({ ...applied, constant_bias: shared }, preset),
    false,
  );
  const axes = asAxes(applied.noise_density);
  axes[0] = -1;
  assert.equal(applied.noise_density[0], 0.001);
});

test("changing pressure noise input preserves the per-reading noise", () => {
  const settings = {
    preset_id: "bmp390",
    sampling_rate_hz: 25,
    noise_rms: 2,
    noise_density: 0,
    noise_bandwidth_hz: null,
    position_m: 0.4,
  };
  const density = pressureNoiseMode(settings, false);
  assert.equal(density.noise_density, 0.4);
  assert.equal(density.noise_rms, null);
  assert.equal(sensorModified(density, { settings }), true);
  assert.deepEqual(pressureNoiseMode(density, true), settings);
  const narrow = pressureNoiseMode({ ...density, noise_bandwidth_hz: 4 }, true);
  assert.equal(narrow.noise_rms, 0.8);
  assert.equal(narrow.noise_density, 0);
  assert.equal(narrow.noise_bandwidth_hz, null);
  assert.equal(
    pressureNoiseMode({ ...settings, noise_rms: 0 }, false).noise_density,
    0,
  );
  assert.equal(
    pressureNoiseMode(
      { ...settings, noise_rms: null, noise_density: [0.4, 0.5, 0.6] },
      true,
    ).noise_rms,
    2,
  );
});
