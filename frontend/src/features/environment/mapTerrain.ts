import { t } from "../../lib/i18n.ts";
import * as Cesium from "cesium";
import { terrainTile } from "../../lib/terrain.ts";
import type { TerrainGrid } from "../../lib/types";

// About 2.4 m between vertices at the equator, finer than 5 m acquisitions.
const LAST_TERRAIN_LEVEL = 18;

export function heightmapProvider(
  options: ConstructorParameters<
    typeof Cesium.CustomHeightmapTerrainProvider
  >[0],
) {
  const provider = new Cesium.CustomHeightmapTerrainProvider(options);
  const levelZeroError = provider.getLevelMaximumGeometricError(0);
  // We can generate any display tile directly. Unknown availability makes
  // Cesium wait on every parent before it can even select the next level.
  provider.getTileDataAvailable = (_x, _y, level) =>
    level <= LAST_TERRAIN_LEVEL;
  // A leaf mask alone still lets Cesium refine upsampled tiles.
  provider.getLevelMaximumGeometricError = (level) =>
    level >= LAST_TERRAIN_LEVEL ? 0 : levelZeroError / 2 ** level;
  provider.requestTileGeometry = (x, y, level) => {
    const heights = options.callback(x, y, level);
    if (heights === undefined) return undefined;
    return Promise.resolve(heights).then(
      (buffer) =>
        new Cesium.HeightmapTerrainData({
          buffer: Array.isArray(buffer) ? new Float64Array(buffer) : buffer,
          width: options.width,
          height: options.height,
          childTileMask: level < LAST_TERRAIN_LEVEL ? 15 : 0,
        }),
    );
  };
  return provider;
}

export function terrainBounds(grid: TerrainGrid, offset: number) {
  let minimum = Infinity,
    maximum = -Infinity;
  for (const row of grid.heights)
    for (const height of row)
      if (height !== null) {
        minimum = Math.min(minimum, height);
        maximum = Math.max(maximum, height);
      }
  if (!Number.isFinite(minimum)) return null;
  const points = [];
  for (const height of [minimum, maximum])
    for (const latitude of [grid.south, grid.north])
      for (const longitude of [grid.west, grid.east])
        points.push(
          Cesium.Cartesian3.fromDegrees(
            longitude,
            latitude,
            height + offset + 1,
          ),
        );
  return { minimum, maximum, points };
}

export function terrainWire(grid: TerrainGrid, offset: number) {
  if (grid.heights.some((row) => row.some((height) => height === null)))
    return [];
  const rows = grid.heights.length,
    columns = grid.heights[0].length;
  const rowStep = Math.ceil((rows - 1) / 16),
    columnStep = Math.ceil((columns - 1) / 16);
  const point = (y: number, x: number) =>
    Cesium.Cartesian3.fromDegrees(
      grid.west + ((grid.east - grid.west) * x) / (columns - 1),
      grid.south + ((grid.north - grid.south) * y) / (rows - 1),
      (grid.heights[y][x] ?? 0) + offset + 1,
    );
  const lines: Cesium.Cartesian3[][] = [];
  const rowLines = new Map<number, Cesium.Cartesian3[]>();
  for (let y = 0; y < rows; y++)
    if (y % rowStep === 0 || y === rows - 1) {
      const line = Array.from({ length: columns }, (_, x) => point(y, x));
      rowLines.set(y, line);
      lines.push(line);
    }
  for (let x = 0; x < columns; x++)
    if (x % columnStep === 0 || x === columns - 1)
      lines.push(
        Array.from(
          { length: rows },
          (_, y) => rowLines.get(y)?.[x] ?? point(y, x),
        ),
      );
  return lines;
}

export function terrainMaterial(): Cesium.Material {
  // Heightmap tiles have no vertex normals; shade their actual mesh derivatives.
  return new Cesium.Material({
    fabric: {
      type: "UarcTerrainRelief",
      source: `czm_material czm_getMaterial(czm_materialInput materialInput) {
        czm_material material = czm_getDefaultMaterial(materialInput);
        vec3 surface = cross(dFdx(materialInput.positionToEyeEC), dFdy(materialInput.positionToEyeEC));
        surface /= max(length(surface), 1.0e-12);
        vec3 world = (czm_inverseView * vec4(-materialInput.positionToEyeEC, 1.0)).xyz;
        vec3 up = normalize(czm_viewRotation * (world * czm_ellipsoidInverseRadii * czm_ellipsoidInverseRadii));
        vec3 east = normalize(czm_viewRotation * vec3(-world.y, world.x, 0.0));
        vec3 north = cross(up, east);
        if (dot(surface, up) < 0.0) surface = -surface;
        vec3 light = normalize(-east + north + up);
        material.diffuse = vec3(0.3 + 0.7 * max(dot(surface, light), 0.0));
        material.alpha = 0.65;
        return material;
      }`,
    },
  });
}

export function terrainProvider(
  grid: TerrainGrid,
  offset: number,
): Cesium.CustomHeightmapTerrainProvider {
  if (grid.heights.some((row) => row.some((height) => height === null)))
    throw new Error(
      t(
        "결측 고도가 있어 3D 지형을 만들 수 없습니다. 위치·조회 반경을 바꿔 다시 가져오세요.",
      ),
    );
  const tilingScheme = new Cesium.GeographicTilingScheme();
  return heightmapProvider({
    tilingScheme,
    width: 33,
    height: 33,
    credit:
      grid.provider === "aws"
        ? new Cesium.Credit(
            t(
              'Terrain Tiles · USGS and contributors · <a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">출처·이용 조건</a>',
            ),
            true,
          )
        : grid.provider === "opentopography"
          ? new Cesium.Credit(
              '<a href="https://opentopography.org/">OpenTopography</a>',
              true,
            )
          : "UARC imported elevation grid",
    callback: (x, y, level) => {
      const tile = tilingScheme.tileXYToRectangle(x, y, level);
      return terrainTile(
        grid,
        {
          west: Cesium.Math.toDegrees(tile.west),
          east: Cesium.Math.toDegrees(tile.east),
          south: Cesium.Math.toDegrees(tile.south),
          north: Cesium.Math.toDegrees(tile.north),
        },
        33,
        offset,
      );
    },
  });
}

export type FlightView =
  | "whole"
  | "side"
  | "overhead"
  | "follow"
  | "body"
  | "site";

/** Select display detail without changing source resolution or the saved DEM. */
export function configureTerrainDetail(
  globe: Cesium.Globe,
  streamAWS: boolean,
  mode: "2D" | "3D",
  view: FlightView,
) {
  // Loading skipped ancestors competes with the visible tiles. Allow more
  // descendants per traversal while the AWS provider bounds actual downloads.
  const generated =
    globe.terrainProvider instanceof Cesium.CustomHeightmapTerrainProvider;
  const streamed3D = generated && streamAWS && mode === "3D";
  globe.preloadAncestors = !generated;
  globe.loadingDescendantLimit = streamed3D ? 50 : 20;
  // Keep the usual two-pixel target on moving replay cameras and local grids.
  globe.maximumScreenSpaceError =
    streamed3D && view !== "follow" && view !== "body" ? 1.5 : 2;
}

function trajectoryView(
  points: Cesium.Cartesian3[],
  sphere: Cesium.BoundingSphere,
  projection: Cesium.Matrix4,
  view: FlightView,
) {
  // Cesium applies heading and pitch in the east-north-up frame of the target.
  const toLocal = Cesium.Matrix4.inverseTransformation(
    Cesium.Transforms.eastNorthUpToFixedFrame(sphere.center),
    new Cesium.Matrix4(),
  );
  const path = points.map((point) =>
    Cesium.Matrix4.multiplyByPoint(toLocal, point, new Cesium.Cartesian3()),
  );

  // Put the largest excursion from launch to the right, even on a return trip.
  let heading = 0;
  let maxDrift = 0.01; // Ignore sub-centimetre noise on vertical flights.
  for (const point of path) {
    const east = point.x - path[0].x;
    const north = point.y - path[0].y;
    const drift = Math.hypot(east, north);
    if (drift > maxDrift) {
      maxDrift = drift;
      heading = Math.atan2(-north, east);
    }
  }

  let pitch = Cesium.Math.toRadians(-32);
  if (view === "side") pitch = Cesium.Math.toRadians(-10);
  if (view === "overhead") {
    pitch = -Math.PI / 2;
    heading = 0;
  }
  const sinH = Math.sin(heading),
    cosH = Math.cos(heading);
  const sinP = Math.sin(pitch),
    cosP = Math.cos(pitch);
  // The projection diagonal scales right/up by the horizontal/vertical field of view.
  // Allow 12% margin at each edge for the markers and labels.
  const scaleX = projection[0] / 0.76;
  const scaleY = projection[5] / 0.76;
  let range = sphere.radius;
  for (const { x, y, z } of path) {
    const right = x * cosH - y * sinH;
    const along = x * sinH + y * cosH;
    const up = z * cosP - along * sinP;
    const depth = along * cosP + z * sinP;
    range = Math.max(
      range,
      Math.abs(right) * scaleX - depth,
      Math.abs(up) * scaleY - depth,
    );
  }
  return new Cesium.HeadingPitchRange(heading, pitch, range);
}

const cameraHolds = new WeakMap<Cesium.Scene, () => void>();

/**
 * Coarse tiles can briefly stand above a framed camera. Cesium would push the
 * camera up and leave it there, so ignore collisions until the terrain is ready.
 */
export function holdCameraWhileTerrainLoads(viewer: Cesium.Viewer) {
  const { scene } = viewer;
  // A refit supersedes the previous camera's pending completion check.
  cameraHolds.get(scene)?.();
  scene.screenSpaceCameraController.enableCollisionDetection = false;
  let wasLoaded = false;
  const release = scene.postRender.addEventListener(() => {
    // The queue can empty for one frame as Cesium switches from a coarse
    // parent to its descendants. Let the next traversal confirm completion.
    if (!scene.globe.tilesLoaded) {
      wasLoaded = false;
      return;
    }
    if (!wasLoaded) {
      wasLoaded = true;
      scene.requestRender();
      return;
    }
    release();
    cameraHolds.delete(scene);
    // Cesium can keep the ground height of a coarse tile after finer ones load.
    // It has no public refresh, and a stale value would still push the camera up.
    (scene as Cesium.Scene & { _globeHeightDirty: boolean })._globeHeightDirty =
      true;
    scene.screenSpaceCameraController.enableCollisionDetection = true;
  });
  cameraHolds.set(scene, release);
}

export function frameMap(
  viewer: Cesium.Viewer,
  mode: "2D" | "3D",
  points: Cesium.Cartesian3[],
  target: "site" | "trajectory" = "site",
  view: FlightView = "whole",
) {
  const sphere = Cesium.BoundingSphere.fromPoints(points);
  sphere.radius = Math.max(sphere.radius, target === "trajectory" ? 30 : 750);
  const canvas = viewer.scene.canvas;
  const { frustum } = viewer.camera;
  const offset =
    mode === "3D" &&
    target === "trajectory" &&
    frustum instanceof Cesium.PerspectiveFrustum
      ? trajectoryView(points, sphere, frustum.projectionMatrix, view)
      : new Cesium.HeadingPitchRange(
          0,
          mode === "3D" ? Cesium.Math.toRadians(-65) : -Math.PI / 2,
          sphere.radius *
            2.8 *
            Math.max(1, canvas.clientHeight / Math.max(1, canvas.clientWidth)),
        );
  const height = Cesium.Cartographic.fromCartesian(sphere.center)?.height ?? 0;
  // Before bathymetry loads, camera collision uses the zero-height ellipsoid.
  // Start above it so loading cannot push the camera away from its framed view.
  offset.range = Math.max(
    offset.range,
    ((view === "side" ? 30 : sphere.radius) - height) / -Math.sin(offset.pitch),
  );
  viewer.camera.viewBoundingSphere(sphere, offset);
  // Restore free camera navigation after framing in the local ENU frame.
  viewer.camera.lookAtTransform(Cesium.Matrix4.IDENTITY);
  viewer.scene.requestRender();
}
