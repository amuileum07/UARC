import assert from "node:assert/strict";
import { test } from "node:test";
import { Box3, MeshBasicMaterial, Vector3 } from "three";
import {
  alignedPosition,
  applyPoses,
  createJoint,
  jointTargets,
  placed,
  station,
  withJointType,
} from "./assembly.ts";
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
    Math.abs(alignedPosition(0.2, solid, "aft", target, "fore") - 0.82) < 1e-12,
  );
  assert.ok(
    Math.abs(alignedPosition(0.2, solid, "fore", target, "center") - 0.65) <
      1e-12,
  );
  // A dense solid moves the CG 5 mm forward; the mounting reference moves equally.
  const uneven = { ...solid, center_of_mass_m: 0.205 };
  assert.ok(
    Math.abs(alignedPosition(0.2, uneven, "center", target, "center") - 0.655) <
      1e-12,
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

const row = (id, low, high, offset) => ({
  id,
  outline_z_radius_m: [
    [low, 0.01],
    [high, 0.01],
  ],
  center_of_mass_m: (low + high) / 2,
  offset,
});
const design = {
  components: [
    { id: "body", component_type: "body_tube", position: 0, length: 0.6 },
    { id: "a", component_type: "mass", position: 0.3, offset_m: [0.01, 0] },
    { id: "b", component_type: "mass", position: 0.5 },
    { id: "fin", component_type: "surface", surface: { position: 0.1 } },
  ],
};
const report = {
  components: [
    row("body", 0, 0.6),
    row("a", 0.25, 0.35),
    row("b", 0.45, 0.55),
    row("fin", 0, 0.1),
  ],
};

test("a new joint keeps the pose and cannot follow its own children", () => {
  const joint = createJoint(design, report, "b", "a");
  assert.equal(joint.gap_m, 0.1);
  assert.deepEqual(joint.offset_m, [-0.01, 0]);
  assert.deepEqual(createJoint(design, report, "fin", "a").offset_m, [0, 0]);
  // Retargeting keeps the pose, the anchors, the angle and the joint type.
  const turned = createJoint(design, report, "b", "a", {
    ...joint,
    joint_type: "slider",
    anchor: "fore",
    target_anchor: "aft",
    angle_deg: 90,
  });
  assert.equal(turned.gap_m, 0.3);
  assert.deepEqual(turned.offset_m, [0, 0.01]);
  assert.deepEqual(turned.gap_limits_m, [0.29, 0.31]);
  const joined = { ...design, joints: [joint] };
  assert.deepEqual(
    jointTargets(joined, "a").map((c) => c.id),
    ["body", "fin"],
  );
  assert.deepEqual(
    jointTargets(joined, "b").map((c) => c.id),
    ["body", "a", "fin"],
  );
});

test("changing the joint type writes only the limits that type accepts", () => {
  const joint = createJoint(design, report, "b", "a");
  const slider = withJointType(joint, "slider");
  assert.deepEqual(slider.gap_limits_m, [0.09, 0.11]);
  assert.equal(slider.angle_limits_deg, null);
  const turning = withJointType({ ...slider, angle_deg: 200 }, "revolute");
  assert.deepEqual(turning.angle_limits_deg, [-180, 200]);
  assert.equal(turning.gap_limits_m, null);
  assert.equal(withJointType(turning, "fixed").angle_limits_deg, null);
});

test("resolved poses move the drawing without editing the stored design", () => {
  const poses = [
    { component_id: "b", position_m: 0.4, offset_m: [0, 0.02] },
    { component_id: "fin", position_m: 0.15 },
  ];
  assert.equal(applyPoses(design, report), design);
  const shown = applyPoses(design, { ...report, joints: poses });
  assert.equal(shown.components[0], design.components[0]);
  assert.equal(shown.components[2].position, 0.4);
  assert.equal(shown.components[3].surface.position, 0.15);
  assert.equal(design.components[2].position, 0.5);
  const parts = previewParts(shown, report);
  assert.deepEqual(
    parts.map((p) => p.offset),
    [
      [0, 0],
      [0.01, 0],
      [0, 0.02],
      [0, 0],
    ],
  );
  const cad = { id: "c", component_type: "cad", rotation_deg: [0, 0, 0] };
  assert.deepEqual(
    placed(cad, { position_m: 1, rotation_deg: [0, 0, 30] }).rotation_deg,
    [0, 0, 30],
  );
});

test("an off-axis solid uses the right-handed body to scene mapping", () => {
  const solid = {
    vertices_m: [
      [0, 0, 0],
      [1, 0, 0],
      [0, 1, 0],
    ],
    faces: [[0, 1, 2]],
  };
  const mesh = cadMesh(
    { id: "c", position: 0.7, offset_m: [0.1, 0.2], solid },
    [0, 0, 0],
    new MeshBasicMaterial(),
  );
  mesh.updateMatrixWorld();
  // Body (x, y, z) is scene (x, z, -y): the vertex at body y = 1 sits at -z.
  const vertex = new Vector3(0, 1, 0).applyMatrix4(mesh.matrixWorld);
  assert.ok(vertex.distanceTo(new Vector3(0.1, 0.7, -1.2)) < 1e-9);
  mesh.geometry.dispose();
  mesh.material.dispose();
});
