import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import {
  desktopApi,
  getDesign,
  getDesignReport,
  installLibrary,
  previewDesign,
  rerunSimulation,
  submitDesign,
  validateConfig,
} from "./bridge.ts";

afterEach(() => {
  delete globalThis.window;
});

test("only sends explicit library requests as JSON to the desktop store", async () => {
  const calls = [];
  globalThis.window = {
    pywebview: {
      api: {
        install_library: async (payload) => {
          calls.push(JSON.parse(payload));
          return [];
        },
      },
    },
  };
  const requests = [
    { source: "drivers" },
    { source: "radiolib" },
    {
      source: "arduino",
      name: "MPU9250",
      version: "0.4.8",
      sha256: "a".repeat(64),
    },
    { source: "github", repository: "adafruit/Adafruit_BusIO", ref: "1.17.4" },
  ];
  for (const request of requests)
    assert.deepEqual(await installLibrary(request), []);
  assert.deepEqual(calls, requests);
});

test("passes JSON arrays to the Python validator and returns its result", async () => {
  globalThis.window = new EventTarget();
  const input = { inertia: [0.08, 0.08, 0.002] };
  window.pywebview = {
    api: {
      validate_config: async (kind, payload) => {
        assert.equal(kind, "rocket");
        assert.deepEqual(JSON.parse(payload), input);
        return input;
      },
    },
  };
  assert.deepEqual(await validateConfig("rocket", input), input);
});

test("waits for pywebviewready when the page loads before the bridge", async () => {
  globalThis.window = new EventTarget();
  const result = validateConfig("environment", {});
  window.pywebview = {
    api: { validate_config: async () => ({ elevation: 120 }) },
  };
  window.dispatchEvent(new Event("pywebviewready"));
  assert.deepEqual(await result, { elevation: 120 });
});

test("propagates Python validation errors", async () => {
  globalThis.window = new EventTarget();
  window.pywebview = {
    api: {
      validate_config: async () => {
        throw new Error("Invalid radius");
      },
    },
  };
  await assert.rejects(validateConfig("rocket", {}), /Invalid radius/);
});

test("fails clearly when opened outside the desktop host", async (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  globalThis.window = new EventTarget();
  const result = validateConfig("flight", {});
  context.mock.timers.tick(10_000);
  await assert.rejects(result, /UARC desktop window/);
});

test("transports numeric designs as JSON for preview and submission", async () => {
  for (const [method, call] of [
    ["preview_design", previewDesign],
    ["submit_design", submitDesign],
  ]) {
    globalThis.window = new EventTarget();
    const input = {
      materials: { stock: { density: 1200 } },
      components: [{ position: 0.4 }],
    };
    window.pywebview = {
      api: {
        [method]: async (payload) => {
          assert.deepEqual(JSON.parse(payload), input);
          return { mass_properties: { mass_kg: 1.2 } };
        },
      },
    };
    assert.deepEqual(await call(input), { mass_properties: { mass_kg: 1.2 } });
  }
});

test("loads saved designs and requests reruns by run ID", async () => {
  for (const [method, call] of [
    ["get_design", getDesign],
    ["get_design_report", getDesignReport],
    ["rerun", rerunSimulation],
  ]) {
    globalThis.window = new EventTarget();
    window.pywebview = {
      api: {
        [method]: async (runId) => {
          assert.equal(runId, "saved-run");
          return { name: "saved design" };
        },
      },
    };
    assert.deepEqual(await call("saved-run"), { name: "saved design" });
  }
});

test("waits when pywebview has created its API object but not registered methods", async () => {
  globalThis.window = new EventTarget();
  window.pywebview = { api: {} };
  const result = validateConfig("environment", {});
  window.pywebview.api.validate_config = async () => ({ elevation: 120 });
  window.dispatchEvent(new Event("pywebviewready"));
  assert.deepEqual(await result, { elevation: 120 });
});

test("exposes whole-rocket STEP import and SU2 CFD lifecycle methods over JSON", async () => {
  const calls = [];
  globalThis.window = {
    pywebview: {
      api: {
        import_step_rocket: async (payload) => {
          calls.push(["import_step_rocket", JSON.parse(payload)]);
          return { design: { name: "rocket" }, mass_properties: {} };
        },
        solve_su2: async (payload, options) => {
          calls.push(["solve_su2", JSON.parse(payload), JSON.parse(options)]);
          return { design: { name: "rocket" }, mass_properties: {} };
        },
        su2_status: async () => "SU2 · Mach 0.3 (3/4)",
        cancel_su2: async () => {
          calls.push(["cancel_su2"]);
        },
        import_status: async () => "Open CASCADE 8.0.1.1.0 설치 중",
        cancel_import: async () => {
          calls.push(["cancel_import"]);
        },
      },
    },
  };
  const api = await desktopApi();
  assert.equal(
    (await api.import_step_rocket('{"name":"tpl"}')).design.name,
    "rocket",
  );
  assert.equal(
    (
      await api.solve_su2(
        '{"name":"rocket"}',
        '{"mach":[0.05,0.1,0.3,0.5],"level":"standard","iterations":1500}',
      )
    ).design.name,
    "rocket",
  );
  assert.equal(await api.su2_status(), "SU2 · Mach 0.3 (3/4)");
  await api.cancel_su2();
  assert.equal(await api.import_status(), "Open CASCADE 8.0.1.1.0 설치 중");
  await api.cancel_import();
  assert.deepEqual(calls, [
    ["import_step_rocket", { name: "tpl" }],
    [
      "solve_su2",
      { name: "rocket" },
      { mach: [0.05, 0.1, 0.3, 0.5], level: "standard", iterations: 1500 },
    ],
    ["cancel_su2"],
    ["cancel_import"],
  ]);
});
