import assert from "node:assert/strict";
import { test } from "node:test";
import { addComponent } from "./edit.ts";
import {
  changeSurface,
  creatableKinds,
  createPart,
  partKind,
  parts,
  surfaceKinds,
} from "./parts.ts";

const inputs = { id: "part", name: "x", material: "stock", radius: 0.03 };

test("every creatable part is recognised as its own kind", () => {
  assert.deepEqual(
    creatableKinds.map((kind) => partKind(createPart(kind, inputs))),
    creatableKinds,
  );
  assert.throws(() => createPart("cad", inputs), /cad/);
  assert.equal(partKind({ surface: {} }), "nose");
  assert.equal(partKind({ mass: 1 }), "mass");
  assert.deepEqual(surfaceKinds, [
    "nose",
    "trapezoidal_fins",
    "elliptical_fins",
    "tail",
  ]);
});

test("a part asks for a material exactly when its model has one", () => {
  for (const kind of creatableKinds)
    assert.equal(
      "material" in createPart(kind, inputs),
      parts[kind].densities.length > 0,
      kind,
    );
});

test("changing a surface keeps its mounting", () => {
  const fins = createPart("trapezoidal_fins", inputs);
  fins.surface.position = 0.42;
  const next = changeSurface(fins, "tail");
  assert.equal(next.surface_type, "tail");
  assert.equal(next.position, 0.42);
  assert.equal(next.rocket_radius, 0.03);
  assert.equal("span" in next, false);
});

test("adding a part and its missing material is one change", () => {
  const bare = { materials: {}, components: [] };
  const tube = addComponent(bare, "body_tube", inputs, "new stock");
  assert.equal(tube.components[0].material, "stock");
  assert.deepEqual(tube.materials.stock, {
    name: "new stock",
    density: 1000,
    density_type: "bulk",
  });
  const cord = { ...inputs, material: "cord" };
  const line = addComponent(tube, "line", cord, "cord");
  assert.equal(line.materials.cord.density_type, "line");
  const fins = addComponent(line, "elliptical_fins", cord, "unused");
  assert.equal(fins.components.at(-1).material, "stock");
  assert.equal(fins.materials, line.materials);
  assert.equal(
    addComponent(bare, "mass", inputs, "x").materials,
    bare.materials,
  );
});
