import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

async function startServer(t) {
  const server = await createServer({
    configFile: false,
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  });
  t.after(() => server.close());
  return server;
}

test("SU2 warns once above any table with subsonic samples, even before preview loads", async (t) => {
  const server = await startServer(t);
  const { Su2Results } = await server.ssrLoadModule(
    "/src/features/rocket/Su2Controls.tsx",
  );
  for (const [machs, expected] of [
    [[0.05, 0.5], 1],
    [[0.9, 1.2], 1],
    [[1, 1.2], 0],
    [[1.05, 2], 0],
  ]) {
    const samples = machs.map((mach) => ({
      mach,
      cd: 0.4,
      iterations: 500,
      cd_range: 0.0001,
      log_rms_density: -6,
    }));
    const table = {
      samples,
      solver_version: "8.6.0",
      gmsh_version: "5.0.0",
      sectors: 8,
      cells: 10000,
      min_sicn: 0.1,
      reference_area_m2: 0.002,
    };
    for (const report of [null, { samples }]) {
      const html = renderToStaticMarkup(
        createElement(Su2Results, { table, report }),
      );
      assert.equal(html.split("NACA RM L53I01").length - 1, expected);
      assert.match(html, /받음각 0° 전체 항력/);
      if (expected) {
        assert.match(html, /아음속.*32~59%.*transonic_v1.*<table>/);
      }
    }
  }
});

test("SU2 layer comparison keeps signed base forces and separate convergence data", async (t) => {
  const server = await startServer(t);
  const { Su2Results } = await server.ssrLoadModule(
    "/src/features/rocket/Su2Controls.tsx",
  );
  const table = {
    body_layers: "SST",
    body_cells: 9950,
    min_sicn: 0.08,
    cells: 20000,
    reference_area_m2: 0.001,
    samples: [0.9, 1.2].map((mach) => ({
      mach,
      cd: 0.2,
      cd_pressure: 0.13,
      skin_friction: 0.07,
      iterations: 600,
      cd_range: 0.0001,
      log_rms_density: -6,
      body_solution: {
        original_base_cd: 0.031,
        base_cd: -0.016,
        max_y_plus: 1.76,
        iterations: 980,
        cd_range: 0.0002,
        log_rms_density: -5.1,
      },
    })),
  };
  const html = renderToStaticMarkup(createElement(Su2Results, { table }));
  assert.equal(html.split("NACA RM L53I01").length - 1, 1);
  assert.match(
    html,
    /축대칭 동체 SST.*바닥 압력 항력계수.*0\.03100.*-0\.01600.*1\.76.*980.*-5\.10/,
  );
  assert.match(html, /핀.*후류/);
});

test("flight incidence correction follows the baseline and the saved override", async (t) => {
  const server = await startServer(t);
  const { DesignContext } = await server.ssrLoadModule(
    "/src/workspaceContexts.tsx",
  );
  const { DragEditor } = await server.ssrLoadModule(
    "/src/features/rocket/DragEditor.tsx",
  );
  function render(inputs) {
    const design = { components: [], ...inputs };
    return renderToStaticMarkup(
      createElement(
        DesignContext.Provider,
        { value: { design, schema: {}, previewState: "pending" } },
        createElement(DragEditor),
      ),
    );
  }
  const automatic = { automatic_drag: { model: "subsonic_v2" } };
  const su2 = {
    su2_drag: {
      samples: [{ mach: 1.2, cd: 0.4, cd_range: 0.0001, log_rms_density: -6 }],
      cells: 10000,
      min_sicn: 0.1,
      reference_area_m2: 0.002,
    },
  };
  for (const design of [automatic, su2]) {
    assert.match(render(design), /받음각 항력 보정.*17°에서 최대 30%/);
    assert.match(
      render({ ...design, angle_of_attack_drag: "off" }),
      /보정을 적용하지 않습니다/,
    );
  }
  assert.match(render({}), /보정을 적용하지 않습니다.*0° 기준일 때만/);
  assert.match(
    render({ angle_of_attack_drag: "niskanen_v1" }),
    /17°에서 최대 30%.*0° 값만 사용/,
  );
});
