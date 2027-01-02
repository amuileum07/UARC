import type { CadPartDesign } from "./types";

/** Axial samples of one solid; narrower features still widen the nearest one. */
const STATIONS = 160;

/** Row x and row z of the same fixed-axis rotation (X, then Y, then Z) as cad.py. */
function sideView(angles: readonly number[]) {
  const [a, b, c] = angles.map((angle) => (angle * Math.PI) / 180);
  const [sx, sy, sz] = [Math.sin(a), Math.sin(b), Math.sin(c)];
  const [cx, cy, cz] = [Math.cos(a), Math.cos(b), Math.cos(c)];
  return {
    x: [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
    z: [-sy, cy * sx, cy * cx],
  };
}

/**
 * Side silhouette of each solid as closed [z, x] polygons in rocket axes.
 *
 * Every axial station keeps the outermost x of the triangles it crosses, so a
 * bracket looks like a bracket instead of its enclosing cylinder. Holes seen
 * from the side are filled.
 */
export function cadOutlines(
  part: CadPartDesign,
  centroid: readonly number[],
): number[][][] {
  const view = sideView(part.rotation_deg ?? [0, 0, 0]);
  const offset = part.offset_m?.[0] ?? 0;
  const project = (row: number[], vertex: readonly number[]) =>
    row.reduce((sum, v, i) => sum + v * (vertex[i] - centroid[i]), 0);
  return [part.solid, ...(part.other_solids ?? [])].map((solid) => {
    const points = solid.vertices_m.map((vertex) => [
      project(view.z, vertex) + part.position,
      project(view.x, vertex) + offset,
    ]);
    let start = Number.POSITIVE_INFINITY;
    let end = Number.NEGATIVE_INFINITY;
    for (const [z] of points) {
      start = Math.min(start, z);
      end = Math.max(end, z);
    }
    const step = (end - start) / STATIONS;
    const low = new Array<number>(STATIONS + 1).fill(Number.POSITIVE_INFINITY);
    const high = new Array<number>(STATIONS + 1).fill(Number.NEGATIVE_INFINITY);
    const widen = (i: number, x: number) => {
      low[i] = Math.min(low[i], x);
      high[i] = Math.max(high[i], x);
    };
    for (const [z, x] of points) widen(Math.round((z - start) / step), x);
    for (const face of solid.faces)
      for (let side = 0; side < 3; side++) {
        const [z0, x0] = points[face[side]];
        const [z1, x1] = points[face[(side + 1) % 3]];
        // A closed solid has every edge twice, once in each direction.
        if (z0 >= z1) continue;
        const last = Math.floor((z1 - start) / step);
        for (let i = Math.ceil((z0 - start) / step); i <= last; i++)
          widen(i, x0 + ((start + i * step - z0) / (z1 - z0)) * (x1 - x0));
      }
    const stations = low.flatMap((x, i) =>
      Number.isFinite(x) ? [[start + i * step, i]] : [],
    );
    return [
      ...stations.map(([z, i]) => [z, high[i]]),
      ...stations.reverse().map(([z, i]) => [z, low[i]]),
    ];
  });
}
