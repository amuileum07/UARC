import { t } from "../../lib/i18n.ts";
import * as Cesium from "cesium";
import type { TerrainGrid } from "../../lib/types";
import { webglContextAttributes } from "../../lib/webgl.ts";
import { bracket, phases } from "../../lib/replay.ts";
import type { Phase, Replay, Segment, Attitude } from "../../lib/replay";
import type { Workspace } from "../../workspaceContexts";

export type MapImagery = "none" | "osm" | "vworld";

export function createCesiumViewer(container: HTMLElement): Cesium.Viewer {
  // This viewer uses local terrain and OSM, not Cesium ion services.
  Cesium.CreditDisplay.cesiumCredit = new Cesium.Credit("");
  const viewer = new Cesium.Viewer(container, {
    baseLayer: false,
    baseLayerPicker: false,
    geocoder: false,
    homeButton: false,
    sceneModePicker: false,
    navigationHelpButton: false,
    animation: false,
    timeline: false,
    fullscreenButton: false,
    infoBox: false,
    selectionIndicator: false,
    requestRenderMode: true,
    showRenderLoopErrors: false,
    contextOptions: { webgl: { ...webglContextAttributes } },
    // Cesium defaults to 4x MSAA even when the canvas disables antialiasing.
    msaaSamples: 1,
    maximumRenderTimeChange: Infinity,
    terrainProvider: new Cesium.EllipsoidTerrainProvider(),
  });
  viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString("#dddddd");
  viewer.scene.backgroundColor = Cesium.Color.fromCssColorString("#f4f4f4");
  viewer.scene.canvas.dataset.msaaSamples = String(viewer.scene.msaaSamples);
  viewer.scene.globe.depthTestAgainstTerrain = true;
  if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = false;
  // Distance fog takes its tint from the atmosphere; keep the relief neutral.
  viewer.scene.globe.atmosphereSaturationShift = -1;
  viewer.scene.atmosphere.saturationShift = -1;
  return viewer;
}

/**
 * Cesium throws a failed star image from the next frame, which drops that frame
 * and looks like a broken map. Load the images again, then go on without stars.
 */
export function keepMapWithoutStars(
  scene: Cesium.Scene,
  onError: (reason: unknown) => void,
) {
  const sky = scene.skyBox as
    | (Cesium.SkyBox & { update: (...args: unknown[]) => unknown })
    | undefined;
  if (!sky) return;
  const update = sky.update;
  let retries = 2;
  sky.update = (...args) => {
    try {
      return update.apply(sky, args);
    } catch (reason) {
      onError(reason);
      if (retries > 0) {
        retries--;
        sky.sources = { ...sky.sources }; // A new object makes Cesium load again.
        scene.requestRender();
      }
      return undefined;
    }
  };
}

export function pickLaunchLocation(
  viewer: Cesium.Viewer,
  position: Cesium.Cartesian2,
): { latitude: number; longitude: number } | null {
  const ray = viewer.camera.getPickRay(position);
  const point =
    (ray && viewer.scene.globe.pick(ray, viewer.scene)) ||
    viewer.camera.pickEllipsoid(position, viewer.scene.globe.ellipsoid);
  if (!point) return null;
  const location = Cesium.Cartographic.fromCartesian(point);
  return {
    latitude: Cesium.Math.toDegrees(location.latitude),
    longitude: Cesium.Math.toDegrees(location.longitude),
  };
}

export function attachImageryLayer(
  viewer: Cesium.Viewer,
  imagery: MapImagery,
  vworldKey: string,
  onError: (message: string) => void,
): (() => void) | undefined {
  viewer.imageryLayers.removeAll();
  let removeError: (() => void) | undefined;
  if (imagery !== "none") {
    if (imagery === "vworld" && !vworldKey) {
      onError(
        t("VWorld API 키를 입력하고 연결을 누르세요. 고도 자료는 유지됩니다."),
      );
      viewer.scene.requestRender();
      return undefined;
    }
    const provider =
      imagery === "vworld"
        ? new Cesium.UrlTemplateImageryProvider({
            url: `https://api.vworld.kr/req/wmts/1.0.0/${encodeURIComponent(vworldKey)}/Satellite/{z}/{y}/{x}.jpeg`,
            maximumLevel: 19,
            credit: new Cesium.Credit(
              t(
                '<a href="https://www.vworld.kr/">공간정보 오픈플랫폼 VWorld</a>',
              ),
              true,
            ),
          })
        : new Cesium.OpenStreetMapImageryProvider({
            url: "https://tile.openstreetmap.org/",
            maximumLevel: 18,
            credit: new Cesium.Credit(
              '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
              true,
            ),
          });
    removeError = provider.errorEvent.addEventListener(() =>
      onError(
        imagery === "vworld"
          ? t(
              "VWorld 배경 요청 실패. API 키·WMTS 권한·등록 서비스 주소를 확인하세요. 고도 자료는 유지됩니다.",
            )
          : t("배경 지도 연결 실패. 고도 자료·좌표·궤적은 별도로 표시됩니다."),
      ),
    );
    const layer = viewer.imageryLayers.addImageryProvider(provider);
    layer.saturation = 0;
  }
  viewer.scene.requestRender();
  return removeError;
}

export interface SecondaryStageOverlay {
  stageId: string;
  name: string;
  order: number;
  times: number[];
  points: Cesium.Cartesian3[];
  impact: Cesium.Cartesian3 | null;
}

interface RenderEntitiesOptions {
  replay: Replay | null;
  launch: Cesium.Cartesian3;
  ground: Cesium.Cartesian3 | undefined;
  grid: TerrainGrid | null | undefined;
  showGrid: boolean;
  meshLines: Cesium.Cartesian3[][];
  trajectoryPoints: Cesium.Cartesian3[];
  secondaryStages?: SecondaryStageOverlay[];
  latestPosition: Cesium.Cartesian3 | undefined;
  result: Workspace["result"];
  flightOffset: number;
}

export function renderMapEntities(
  viewer: Cesium.Viewer,
  {
    replay,
    launch,
    ground,
    grid,
    showGrid,
    meshLines,
    trajectoryPoints,
    secondaryStages = [],
    latestPosition,
    result,
    flightOffset,
  }: RenderEntitiesOptions,
): Cesium.Entity | null {
  viewer.entities.removeAll();
  let marker: Cesium.Entity | null = null;
  viewer.entities.add({
    id: "launch-site",
    position: launch,
    point: {
      pixelSize: 9,
      color: Cesium.Color.WHITE,
      outlineColor: Cesium.Color.BLACK,
      outlineWidth: 2,
      disableDepthTestDistance: Infinity,
    },
    label: {
      text: result ? t("실행 발사점") : t("발사점"),
      font: "12px sans-serif",
      pixelOffset: new Cesium.Cartesian2(0, -18),
      fillColor: Cesium.Color.BLACK,
      showBackground: true,
      backgroundColor: Cesium.Color.WHITE.withAlpha(0.8),
      disableDepthTestDistance: Infinity,
    },
  });
  if (ground)
    viewer.entities.add({
      id: "ground-station",
      position: ground,
      point: {
        pixelSize: 9,
        color: Cesium.Color.BLACK,
        outlineColor: Cesium.Color.WHITE,
        outlineWidth: 2,
        disableDepthTestDistance: Infinity,
      },
      label: {
        text: t("지상국"),
        font: "12px sans-serif",
        pixelOffset: new Cesium.Cartesian2(0, 18),
        fillColor: Cesium.Color.BLACK,
        showBackground: true,
        backgroundColor: Cesium.Color.WHITE.withAlpha(0.8),
        disableDepthTestDistance: Infinity,
      },
    });
  if (grid)
    viewer.entities.add({
      polyline: {
        positions: Cesium.Cartesian3.fromDegreesArray([
          grid.west,
          grid.south,
          grid.east,
          grid.south,
          grid.east,
          grid.north,
          grid.west,
          grid.north,
          grid.west,
          grid.south,
        ]),
        clampToGround: true,
        width: 1,
        material: Cesium.Color.fromCssColorString("#888888"),
      },
    });
  for (const positions of showGrid ? meshLines : [])
    viewer.entities.add({
      polyline: {
        positions,
        width: 1,
        material: Cesium.Color.fromCssColorString("#777777").withAlpha(0.7),
        arcType: Cesium.ArcType.NONE,
      },
    });
  if (trajectoryPoints.length > 1 && replay) {
    const positionAt = (time: number) =>
      flightPosition(trajectoryPoints, bracket(replay.times, time));
    for (const [i, section] of replay.sections.entries()) {
      const line = trajectoryPoints.filter(
        (_, i) =>
          replay.times[i] > section.start && replay.times[i] < section.end,
      );
      viewer.entities.add({
        id: i === 0 ? "flight-trajectory" : `flight-trajectory-${i}`,
        polyline: {
          positions: [
            positionAt(section.start),
            ...line,
            positionAt(section.end),
          ],
          width: 4,
          material: phaseLine(section.phase),
          clampToGround: false,
          arcType: Cesium.ArcType.NONE,
        },
      });
    }
    const peak = result?.summary.apogee_time_s;
    if (peak != null && result?.summary.apogee_agl_m != null) {
      viewer.entities.add({
        id: "flight-apogee",
        position: positionAt(peak),
        point: {
          pixelSize: 8,
          color: Cesium.Color.WHITE,
          outlineColor: Cesium.Color.BLACK,
          outlineWidth: 2,
          disableDepthTestDistance: Infinity,
        },
        label: {
          text: `${t("최고점")} ${result.summary.apogee_agl_m.toFixed(1)} m`,
          font: "12px sans-serif",
          pixelOffset: new Cesium.Cartesian2(0, -18),
          fillColor: Cesium.Color.BLACK,
          showBackground: true,
          backgroundColor: Cesium.Color.WHITE.withAlpha(0.8),
          disableDepthTestDistance: Infinity,
        },
      });
    }
    marker = viewer.entities.add({
      id: "flight-position",
      position: latestPosition || trajectoryPoints[0],
      point: {
        pixelSize: 8,
        color: Cesium.Color.WHITE,
        outlineColor: Cesium.Color.BLACK,
        outlineWidth: 2,
        disableDepthTestDistance: Infinity,
      },
    });
  }
  const summary = result?.summary;
  if (
    summary?.landed &&
    summary.impact_latitude != null &&
    summary.impact_longitude != null
  )
    viewer.entities.add({
      id: "impact-site",
      position: Cesium.Cartesian3.fromDegrees(
        summary.impact_longitude,
        summary.impact_latitude,
        (summary.impact_elevation_m ?? 0) + flightOffset,
      ),
      point: {
        pixelSize: 11,
        color: Cesium.Color.BLACK,
        disableDepthTestDistance: Infinity,
      },
      label: {
        text: t("예측 착륙"),
        font: "12px sans-serif",
        pixelOffset: new Cesium.Cartesian2(0, 20),
        showBackground: true,
        disableDepthTestDistance: Infinity,
      },
    });
  const stageColors = ["#8e5a1d", "#6c3e99", "#2a7185"];
  for (const [idx, stage] of secondaryStages.entries()) {
    if (stage.points.length < 2) continue;
    const color = Cesium.Color.fromCssColorString(
      stageColors[idx % stageColors.length],
    );
    viewer.entities.add({
      id: `stage-trajectory-${stage.order}`,
      polyline: {
        positions: stage.points,
        width: 3,
        material: new Cesium.PolylineDashMaterialProperty({
          color,
          dashLength: 14,
          gapColor: Cesium.Color.WHITE.withAlpha(0.65),
        }),
        clampToGround: false,
        arcType: Cesium.ArcType.NONE,
      },
    });
    viewer.entities.add({
      id: `stage-position-${stage.stageId}`,
      position: stage.points[0],
      point: {
        pixelSize: 7,
        color,
        outlineColor: Cesium.Color.WHITE,
        outlineWidth: 2,
        disableDepthTestDistance: Infinity,
      },
    });
    if (stage.impact)
      viewer.entities.add({
        id: `stage-impact-${stage.order}`,
        position: stage.impact,
        point: {
          pixelSize: 9,
          color,
          outlineColor: Cesium.Color.WHITE,
          outlineWidth: 1.5,
          disableDepthTestDistance: Infinity,
        },
        label: {
          text: t("{0} 예측 착륙", stage.name),
          font: "12px sans-serif",
          // Stages often land close together, so each label gets its own row.
          pixelOffset: new Cesium.Cartesian2(0, 40 + 22 * idx),
          showBackground: true,
          disableDepthTestDistance: Infinity,
        },
      });
  }
  viewer.scene.requestRender();
  return marker;
}

export function flightPosition(points: Cesium.Cartesian3[], s: Segment) {
  return Cesium.Cartesian3.lerp(
    points[s.left],
    points[s.right],
    s.fraction,
    new Cesium.Cartesian3(),
  );
}

function phaseLine(phase: Phase) {
  return new Cesium.PolylineOutlineMaterialProperty({
    color: Cesium.Color.fromCssColorString(phases[phase].color),
    outlineColor: Cesium.Color.WHITE,
    outlineWidth: 1,
  });
}

export function lookFromBody(
  camera: Cesium.Camera,
  launch: Cesium.Cartesian3,
  position: Cesium.Cartesian3,
  attitude: Attitude,
) {
  const [w, x, y, z] = attitude;
  const rotation = Cesium.Matrix3.fromQuaternion(
    new Cesium.Quaternion(x, y, z, w),
  );
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(launch);
  const axis = (i: number) =>
    Cesium.Matrix4.multiplyByPointAsVector(
      enu,
      Cesium.Matrix3.getColumn(rotation, i, new Cesium.Cartesian3()),
      new Cesium.Cartesian3(),
    );
  camera.setView({
    destination: position,
    orientation: { direction: axis(2), up: axis(1) },
  });
}
