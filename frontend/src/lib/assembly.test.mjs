import assert from "node:assert/strict";
import { test } from "node:test";
import { Box3, MeshBasicMaterial, Vector3 } from "three";
import { alignedPosition, station } from "./assembly.ts";
import { cadMesh, cadAngles, cadOrientation } from "./cadMesh.ts";
import { editDesign } from "./edit.ts";
import { previewParts } from "./geometry.ts";

test("axial alignment uses the actual extrema and centroid rather than array order", () => {
  const target = {
    outline_z_radius_m: [
      [0.8, 0],
      [0.6, 0.03],
      [0.7, 0.02],
    ],
    center_of_mass_m: 0.66,
  };
  const solid = {
    outline_z_radius_m: [
      [0.18, 0.02],
      [0.21, 0.02],
    ],
    center_of_mass_m: 0.2,
  };
  assert.equal(station(target, "aft"), 0.6);
  assert.equal(station(target, "fore"), 0.8);
  assert.ok(
    Math.abs(alignedPosition(solid, "aft", target, "fore") - 0.82) < 1e-12,
  );
  assert.ok(
    Math.abs(alignedPosition(solid, "fore", target, "center") - 0.65) < 1e-12,
  );
  assert.equal(
    station({ outline_z_radius_m: [], center_of_mass_m: 1 }, "aft"),
    1,
  );
});

test("Three.js world transforms reproduce the body frame after gizmo rotation", () => {
  for (const angles of [
    [0, 0, 0],
    [15, -33, 42],
    [90, 0, 0],
    [0, 90, -45],
    [180, 0, 0],
  ]) {
    const rotation = cadOrientation(angles);
    const saved = cadAngles(rotation);
    assert.ok(rotation.angleTo(cadOrientation(saved)) < 1e-6);
  }
  const up = new Vector3(0, 0, 1).applyQuaternion(cadOrientation([0, 0, 0]));
  assert.ok(up.distanceTo(new Vector3(0, 1, 0)) < 1e-8);
  const turned = new Vector3(0, 1, 0).applyQuaternion(
    cadOrientation([90, 0, 0]),
  );
  assert.ok(turned.distanceTo(new Vector3(0, 1, 0)) < 1e-8);
});

test("solid mounts by its centroid, remains an internal part, and can be moved without rebuilding mesh data", () => {
  const part = {
    id: "cad1",
    component_type: "cad",
    position: 0.7,
    solid: {
      vertices_m: [
        [10, 20, 30],
        [11, 20, 30],
        [10, 21, 30],
        [10, 20, 31],
      ],
      faces: [
        [0, 1, 2],
        [0, 1, 3],
        [0, 2, 3],
        [1, 2, 3],
      ],
    },
  };
  const mesh = cadMesh(part, [10.25, 20.25, 30.25], new MeshBasicMaterial());
  const box = new Box3().setFromObject(mesh);
  assert.ok(Math.abs(box.min.y - 0.45) < 1e-6);
  assert.ok(Math.abs(box.max.y - 1.45) < 1e-6);
  assert.equal(mesh.userData.componentId, part.id);
  assert.equal(mesh.geometry.attributes.position.count, 12);
  const shifted = {
    ...part.solid,
    vertices_m: part.solid.vertices_m.map(([x, y, z]) => [x + 3, y, z]),
  };
  const group = cadMesh(
    { ...part, other_solids: [shifted] },
    [11.75, 20.25, 30.25],
    mesh.material,
  );
  const combined = new Box3().setFromObject(group);
  assert.equal(group.geometry.attributes.position.count, 24);
  assert.equal(combined.max.x - combined.min.x, 4);
  group.geometry.dispose();
  const original = { components: [part] };
  const next = editDesign(original, ["components", "0", "position"], 0.25);
  assert.equal(next.components[0].solid, part.solid);
  assert.equal(part.position, 0.7);
  const parts = previewParts(next, {
    components: [
      {
        id: part.id,
        outline_z_radius_m: [
          [0, 0.1],
          [1, 0.1],
        ],
      },
    ],
  });
  assert.equal(parts[0].type, "internal");
  mesh.material.dispose();
  mesh.geometry.dispose();
});
