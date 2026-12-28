import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { designHistory, startHistory } from "./designHistory.ts";
import { editDesign } from "./edit.ts";

const example = JSON.parse(
  readFileSync(
    new URL("../../../examples/design.json", import.meta.url),
    "utf8",
  ),
);
const start = () => startHistory(example, "body");
const play = (state, ...actions) => actions.reduce(designHistory, state);
const set = (path, value, typing) => ({
  type: "change",
  update: (design) => editDesign(design, path, value),
  typing,
});
const name = (value, typing) => set(["name"], value, typing);

test("undo and redo restore the exact design, selection and clean state", () => {
  const edited = play(
    start(),
    { type: "change", update: (d) => ({ ...d, components: [] }) },
    { type: "select", selection: "nose" },
  );
  const undone = play(edited, { type: "undo" });
  assert.equal(undone.present.design, example);
  assert.equal(undone.present.selection, "body");
  assert.equal(undone.saved, undone.present.design);
  assert.deepEqual(play(undone, { type: "redo" }).present, edited.present);
  assert.equal(play(undone, { type: "undo" }), undone);
  assert.equal(play(undone, name("x")).future.length, 0);
});

test("typing in one field is one step until focus, saving or undo ends it", () => {
  const typed = play(start(), name("a", "name"), name("ab", "name"));
  assert.equal(typed.past.length, 1);
  assert.equal(play(typed, { type: "seal" }, name("c", "name")).past.length, 2);
  assert.equal(play(typed, set(["motor_position"], 1, "m")).past.length, 2);
  const saved = play(typed, { type: "saved", design: typed.present.design });
  const next = play(saved, name("abc", "name"), { type: "undo" });
  assert.equal(next.present.design.name, "ab");
  assert.equal(next.saved, next.present.design);
});

test("fetched environment data adds no step and survives undo", () => {
  const terrain = { provider: "aws" };
  const fetched = {
    type: "automatic",
    update: (design) =>
      design.environment.terrain
        ? design
        : { ...design, environment: { ...design.environment, terrain } },
  };
  const state = play(start(), name("a"), fetched);
  assert.equal(state.past.length, 1);
  const undone = play(state, { type: "undo" });
  assert.equal(undone.present.design.environment.terrain, terrain);
  assert.equal(
    undone.present.design.environment,
    state.present.design.environment,
  );
  // A fetch alone is not an edit the user has to save.
  assert.equal(undone.present.design, undone.saved);
});

test("opening another design can be undone without losing unsaved edits", () => {
  const other = { ...example, name: "other" };
  const edited = play(start(), name("draft"));
  const opened = play(edited, { type: "open", design: other, saved: other });
  assert.equal(opened.present.design, opened.saved);
  const back = play(opened, { type: "undo" });
  assert.equal(back.present.design.name, "draft");
  assert.notEqual(back.present.design, back.saved);
});

test("the history is bounded", () => {
  const edits = Array.from({ length: 130 }, (_, i) => name(`n${i}`));
  assert.equal(play(start(), ...edits).past.length, 100);
});
