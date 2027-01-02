import assert from "node:assert/strict";
import test from "node:test";
import { noseAxes, noseAxis, pointToNose } from "./assembly.ts";
import { cadOutlines } from "./cadOutline.ts";
import { cadOrientation } from "./cadMesh.ts";
import { Vector3 } from "three";

/** Closed extrusion along y of an L in the x-z plane: a foot and a wall. */
function bracket() {
  const ring = [
    [0, 0],
    [0.08, 0],
    [0.08, 0.004],
    [0.004, 0.004],
    [0.004, 0.04],
    [0, 0.04],
  ];
  const vertices_m = [0, 0.03].flatMap((y) => ring.map(([x, z]) => [x, y, z]));
  const caps = [
    [0, 1, 2],
    [0, 2, 3],
    [0, 3, 4],
    [0, 4, 5],
  ];
  const faces = [
    ...caps,
    ...caps.map(([a, b, c]) => [c + 6, b + 6, a + 6]),
    ...ring.flatMap((_, i) => {
      const j = (i + 1) % 6;
      return [
        [j, i, i + 6],
        [j, i + 6, j + 6],
      ];
    }),
  ];
  return { vertices_m, faces };
}
const centroid = [0.02, 0.015, 0.01];
const part = {
  id: "l",
  component_type: "cad",
  position: 0.5,
  offset_m: [0.1, 0],
  solid: bracket(),
};
const near = (actual, expected, tolerance = 1e-9) =>
  assert.ok(
    Math.abs(actual - expected) < tolerance,
    `${actual} != ${expected}`,
  );
const width = (outline, z) => {
  const xs = outline.filter((p) => Math.abs(p[0] - z) < 2e-4).map((p) => p[1]);
  return Math.max(...xs) - Math.min(...xs);
};

test("the side view follows the solid instead of its enclosing cylinder", () => {
  const [outline] = cadOutlines(part, centroid);
  const z = outline.map((p) => p[0]);
  near(Math.min(...z), 0.49);
  near(Math.max(...z), 0.53);
  near(Math.min(...outline.map((p) => p[1])), 0.08);
  near(width(outline, 0.492), 0.08);
  near(width(outline, 0.51), 0.004);
  const far = { ...part, other_solids: [bracket()] };
  assert.equal(cadOutlines(far, centroid).length, 2);
});

test("the side view and the 3D view turn a part the same way", () => {
  for (const rotation_deg of [[30, -50, 110], ...Object.values(noseAxes)]) {
    const turn = cadOrientation(rotation_deg);
    const scene = part.solid.vertices_m.map((v) =>
      new Vector3(...v.map((x, i) => x - centroid[i])).applyQuaternion(turn),
    );
    const [outline] = cadOutlines({ ...part, rotation_deg }, centroid);
    for (const pick of [Math.min, Math.max]) {
      near(
        pick(...outline.map((p) => p[0])),
        pick(...scene.map((v) => v.y)) + 0.5,
      );
      near(
        pick(...outline.map((p) => p[1])),
        pick(...scene.map((v) => v.x)) + 0.1,
      );
    }
  }
});

test("choosing the nose axis turns the part and keeps its rear in place", () => {
  for (const [axis, direction] of [
    ["+X", [1, 0, 0]],
    ["−X", [-1, 0, 0]],
    ["+Y", [0, 1, 0]],
    ["−Y", [0, -1, 0]],
    ["+Z", [0, 0, 1]],
    ["−Z", [0, 0, -1]],
  ]) {
    const turned = pointToNose(part, centroid, axis);
    assert.equal(noseAxis(turned.rotation_deg), axis);
    const nose = new Vector3(...direction).applyQuaternion(
      cadOrientation(turned.rotation_deg),
    );
    near(nose.y, 1);
    const [outline] = cadOutlines(turned, centroid);
    near(Math.min(...outline.map((p) => p[0])), 0.49, 2e-9);
  }
  assert.equal(noseAxis([0, 10, 0]), "");
  assert.equal(part.position, 0.5);
});
