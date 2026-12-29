import assert from "node:assert/strict";
import test from "node:test";
import { groundPlace, groundPolar, newGroundStation } from "./ground.ts";

const near = (value, expected, delta) =>
  assert.ok(Math.abs(value - expected) <= delta, `${value} is not ${expected}`);

test("turns a distance and a bearing into coordinates and back", () => {
  for (const pad of [
    { latitude: 35.5, longitude: 129.2 },
    { latitude: -40, longitude: 179.9999 },
  ])
    for (const [distance, bearing] of [
      [100, 0],
      [250, 90],
      [1200, 215],
    ]) {
      const place = groundPolar(pad, groundPlace(pad, distance, bearing));
      near(place.distance, distance, 1e-4);
      near(place.bearing, bearing, 1e-4);
    }
});

test("puts a new station 100 m north of the pad", () => {
  const pad = { latitude: 35.5, longitude: 129.2 };
  const station = newGroundStation(pad);
  near(station.latitude, 35.5 + 100 / 111195, 1e-7);
  near(station.longitude, 129.2, 1e-9);
  // The same offset as the Python test of app.avionics.radio_link.
  near(
    groundPolar(pad, { latitude: 35.501, longitude: 129.2 }).distance,
    111.2,
    0.3,
  );
});
