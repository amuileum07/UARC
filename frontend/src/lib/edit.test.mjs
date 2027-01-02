import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  addComponent,
  componentRemovalIssue,
  editDesign,
  hasAirframe,
  missingPart,
  removeDesignComponent,
} from "./edit.ts";

const example = JSON.parse(
  readFileSync(
    new URL("../../../examples/design.json", import.meta.url),
    "utf8",
  ),
);

test("deleting an added component preserves the original and unrelated inputs", () => {
  const added = {
    ...example,
    components: [
      ...example.components,
      { id: "added", component_type: "mass", mass: 0.1, position: 0.4 },
    ],
  };
  assert.equal(componentRemovalIssue(added, "added"), "");
  const removed = removeDesignComponent(added, "added");
  assert.deepEqual(removed.components, example.components);
  assert.equal(added.components.at(-1).id, "added");
  assert.equal(removed.environment, added.environment);
  assert.equal(removed.motor, added.motor);
  assert.equal(removed.materials, added.materials);
});

test("all component kinds can be removed while geometry remains", () => {
  for (const component of example.components) {
    assert.equal(componentRemovalIssue(example, component.id), "");
    assert.equal(
      removeDesignComponent(example, component.id).components.some(
        (part) => part.id === component.id,
      ),
      false,
    );
  }
});

test("every part can be deleted, and a flight then names what is missing", () => {
  assert.equal(missingPart(example), null);
  assert.equal(missingPart({ ...example, motor: null }), "motor");
  // A drop starts in the air, and an upper stage may hold the only motor.
  const flight = { ...example.flight, initial_solution: [0, 0, 0, 100] };
  assert.equal(missingPart({ ...example, motor: null, flight }), null);
  const stages = [{ id: "a" }, { id: "b", motor: example.motor }];
  assert.equal(missingPart({ ...example, motor: null, stages }), null);
  let design = example;
  for (const { id } of example.components) {
    assert.equal(componentRemovalIssue(design, id), "");
    design = removeDesignComponent(design, id);
  }
  assert.deepEqual(design.components, []);
  assert.equal(hasAirframe(design), false);
  assert.equal(missingPart(design), "airframe");
});

test("a rocket built from nothing has its nose on its tube in either order", () => {
  const add = (design, kind, radius = 0.025) =>
    addComponent(
      design,
      kind,
      { id: kind, name: kind, material: "new", radius },
      "재질",
    );
  const tip = (design) =>
    design.components.find((part) => part.id === "nose").surface.position;
  const empty = { ...example, materials: {}, components: [] };
  assert.equal(tip(add(add(empty, "nose"), "body_tube")), 0.8);
  const tube = add(empty, "body_tube");
  assert.equal(tip(add(tube, "nose")), 0.8);
  const long = editDesign(tube, ["components", "0", "length"], 1.5);
  assert.equal(tip(add(long, "nose")), 1.7);
});

test("missing or special selections are not deleted, and a stage keeps its airframe", () => {
  const design = {
    ...example,
    components: example.components.filter(
      (part) => part.component_type !== "surface",
    ),
  };
  for (const id of ["missing", "assembly", "motor", "materials", "flight"]) {
    assert.ok(componentRemovalIssue(design, id));
    assert.equal(removeDesignComponent(design, id), design);
  }
  const staged = {
    ...example,
    stages: [{ id: "a" }, { id: "b" }],
    components: example.components.map((part) => ({
      ...part,
      stage_id: part.id === "body" ? "a" : "b",
    })),
  };
  assert.match(componentRemovalIssue(staged, "body"), /동체/);
  assert.equal(removeDesignComponent(staged, "body"), staged);
});

test("removing a part drops only the joints that mention it", () => {
  const joints = [
    { component_id: "payload", target_id: "body" },
    { component_id: "recovery", target_id: "payload" },
    { component_id: "nose", target_id: "body" },
  ];
  const removed = removeDesignComponent({ ...example, joints }, "payload");
  assert.deepEqual(removed.joints, [joints[2]]);
  assert.equal("joints" in removeDesignComponent(example, "payload"), false);
});

test("a measured fin profile never survives another section or surface", () => {
  const index = String(example.components.findIndex((c) => c.id === "fins"));
  const fin_profile = {
    stations: [
      [0, 0],
      [0.5, 1],
      [1, 0],
    ],
  };
  const design = editDesign(example, ["components", index], {
    ...example.components[index],
    fin_section: "double_wedge",
    fin_profile,
  });
  const edited = editDesign(design, ["components", index, "thickness"], 0.003);
  assert.deepEqual(edited.components[index].fin_profile, fin_profile);
  const flat = editDesign(design, ["components", index, "fin_section"], null);
  assert.equal("fin_profile" in flat.components[index], false);
  const tail = editDesign(design, ["components", index, "surface"], {
    surface_type: "tail",
  });
  assert.equal("fin_section" in tail.components[index], false);
  assert.equal("fin_profile" in tail.components[index], false);
  assert.deepEqual(design.components[index].fin_profile, fin_profile);
});
