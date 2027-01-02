import assert from "node:assert/strict";
import test from "node:test";
import { actionAlerts, runStatus } from "./runStatus.ts";

const ready = {
  problems: {},
  previewState: "ready",
  missing: null,
  elevationIssue: "",
  terrainBusy: false,
  terrainError: "",
  weatherStale: false,
};

test("an invalid field blocks a run even while the last preview is ready", () => {
  assert.equal(runStatus(ready).state, "ready");
  assert.deepEqual(
    runStatus({
      ...ready,
      problems: { "field:a": "길이: 유효한 수를 입력하세요.", "field:b": "x" },
    }),
    { state: "blocked", message: "길이: 유효한 수를 입력하세요. (외 1건)" },
  );
});

test("pending data is busy; failed data blocks with its actual cause", () => {
  const missing = { ...ready, elevationIssue: "지형이 필요합니다." };
  assert.equal(runStatus({ ...missing, terrainBusy: true }).state, "busy");
  assert.deepEqual(runStatus({ ...missing, terrainError: "AWS 실패" }), {
    state: "blocked",
    message: "AWS 실패",
  });
  // Manual launch height does not depend on the optional terrain download.
  assert.equal(
    runStatus({ ...ready, terrainError: "AWS 실패" }).state,
    "ready",
  );
  assert.equal(runStatus({ ...ready, weatherStale: true }).state, "busy");
  const problems = { weather: "기상 실패" };
  assert.deepEqual(runStatus({ ...ready, weatherStale: true, problems }), {
    state: "blocked",
    message: "기상 실패",
  });
  // A failed optional forecast leaves the applied atmosphere usable.
  assert.equal(runStatus({ ...ready, problems }).state, "ready");
});

test("invalid designs report the validation message", () => {
  assert.deepEqual(
    runStatus({
      ...ready,
      previewState: "invalid",
      problems: { preview: "두께 오류" },
    }),
    { state: "blocked", message: "두께 오류" },
  );
  assert.equal(runStatus({ ...ready, previewState: "pending" }).state, "busy");
});

test("a rocket without an airframe or motor says what to add", () => {
  const empty = { ...ready, previewState: "empty", missing: "airframe" };
  for (const input of [empty, { ...empty, terrainBusy: true }]) {
    assert.equal(runStatus(input).state, "blocked");
    assert.match(runStatus(input).message, /외형 부품/);
  }
  const unpowered = runStatus({ ...ready, missing: "motor" });
  assert.equal(unpowered.state, "blocked");
  assert.match(unpowered.message, /모터/);
});

test("only failed actions become alerts", () => {
  assert.deepEqual(
    actionAlerts({
      "field:a": "x",
      preview: "x",
      weather: "x",
      action: "저장 실패",
      terrain: "지형 실패",
    }),
    [
      ["action", "저장 실패"],
      ["terrain", "지형 실패"],
    ],
  );
});
