import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("SU2 warns once above any table with subsonic samples, even before preview loads", async (t) => {
  const server = await createServer({
    configFile: false,
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  });
  t.after(() => server.close());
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
      if (expected) {
        assert.match(html, /아음속.*32~59%.*subsonic_v1.*<table>/);
      }
    }
  }
});
