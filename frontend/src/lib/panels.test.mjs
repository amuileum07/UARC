import assert from "node:assert/strict";
import test from "node:test";
import { defaultLayout, panelPlacement } from "./panels.ts";

const open =
  (...ids) =>
  (id) =>
    ids.includes(id);

test("reopened panels return to their usual side", () => {
  assert.deepEqual(panelPlacement("jobs", open("rocket", "properties")), {
    initialHeight: 180,
    position: { referencePanel: "rocket", direction: "below" },
  });
  assert.deepEqual(panelPlacement("explorer", open("results")), {
    initialWidth: 230,
    position: { referencePanel: "results", direction: "left" },
  });
  // A side group that is still open keeps its size and gains a tab.
  assert.deepEqual(
    panelPlacement("environment", open("rocket", "properties")),
    {
      position: { referencePanel: "properties" },
    },
  );
});

test("panels can be restored without any central panel", () => {
  assert.deepEqual(panelPlacement("rocket", open("properties", "jobs")), {
    position: { referencePanel: "properties", direction: "left" },
  });
  assert.deepEqual(panelPlacement("jobs", open("explorer")).position, {
    direction: "below",
  });
  assert.deepEqual(panelPlacement("rocket", open()), {});
});

test("the default layout opens every panel once", () => {
  const panels = new Map();
  const active = [];
  defaultLayout({
    clear: () => panels.clear(),
    getPanel: (id) => panels.get(id),
    addPanel(options) {
      assert.ok(!panels.has(options.id));
      const reference = options.position?.referencePanel;
      if (reference) assert.ok(panels.has(reference));
      const panel = {
        options,
        api: { setActive: () => active.push(options.id) },
      };
      panels.set(options.id, panel);
      return panel;
    },
  });
  assert.equal(panels.size, 8);
  assert.deepEqual(active, ["rocket", "properties"]);
});
