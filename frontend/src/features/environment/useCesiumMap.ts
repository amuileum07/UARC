import { t } from "../../lib/i18n.ts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as Cesium from "cesium";
import { reportFrontendError } from "../../lib/diagnostics";
import { flightCoordinates, flightPath } from "../../lib/geography";
import { bracket } from "../../lib/replay";
import type { Frame, Replay } from "../../lib/replay";
import { detachedStageCount, sampleMultistageAt } from "../../lib/staging";
import { streamsAwsTerrain } from "../../lib/terrain";
import { createFlightModel } from "./flightModel";
import type { FlightView } from "./mapTerrain";
import type {
  GroundStation,
  RocketDesign,
  TerrainRequest,
} from "../../lib/types";
import type { Workspace } from "../../workspaceContexts";
import { awsTerrainProvider } from "./awsTerrain";
import {
  keepMapWithoutStars,
  attachImageryLayer,
  createCesiumViewer,
  flightPosition,
  lookFromBody,
  pickLaunchLocation,
  renderMapEntities,
} from "./cesiumScene";
import type { MapImagery, SecondaryStageOverlay } from "./cesiumScene";
import {
  configureTerrainDetail,
  frameMap,
  holdCameraWhileTerrainLoads,
  terrainBounds,
  terrainMaterial,
  terrainProvider,
  terrainWire,
} from "./mapTerrain";

interface UseCesiumMapOptions {
  environment: RocketDesign["environment"];
  groundStation: GroundStation | null | undefined;
  result: Workspace["result"];
  mapMode: "design" | "result";
  resultView: number;
  terrainSource: NonNullable<TerrainRequest["provider"]>;
  vworldKey: string;
  pickingSite: boolean;
  frame: Frame | null;
  replay: Replay | null;
  placeSite: (latitude: number, longitude: number) => void;
  setPickingSite: (picking: boolean) => void;
  mode: "2D" | "3D";
  setMode: (mode: "2D" | "3D") => void;
  imagery: MapImagery;
  showGrid: boolean;
}

export function useCesiumMap({
  environment,
  groundStation,
  result,
  mapMode,
  resultView,
  terrainSource,
  vworldKey,
  pickingSite,
  frame,
  replay,
  placeSite,
  setPickingSite,
  mode,
  setMode,
  imagery,
  showGrid,
}: UseCesiumMapOptions) {
  const container = useRef<HTMLDivElement>(null);
  const viewer = useRef<Cesium.Viewer | null>(null);
  const marker = useRef<Cesium.Entity | null>(null);
  const model = useRef<ReturnType<typeof createFlightModel> | null>(null);
  const [modelError, setModelError] = useState("");
  const [view, setView] = useState<FlightView>("whole");
  const inBodyView = view === "body" && mode === "3D";
  const [renderError, setRenderError] = useState("");
  const [imageryError, setImageryError] = useState("");
  const [terrainError, setTerrainError] = useState("");
  const [streamError, setStreamError] = useState("");
  const [streamFallback, setStreamFallback] = useState(false);
  const [dataError, setDataError] = useState("");
  const [ready, setReady] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const env = result?.design.environment || environment;
  const grid = env.terrain;
  const streamAWS = streamsAwsTerrain(grid, terrainSource);
  const hasTerrain = !!grid || streamAWS;
  // Streamed tiles are heights above mean sea level, also before a grid is loaded.
  const terrainOffset =
    grid?.reference === "ellipsoid" ? 0 : (env.geoid_undulation_m ?? 0);
  const terrainShape = useMemo(
    () => (grid ? terrainBounds(grid, terrainOffset) : null),
    [grid, terrainOffset],
  );
  const terrainRange = terrainShape
    ? `${terrainShape.minimum.toFixed(0)}–${terrainShape.maximum.toFixed(0)} m`
    : "";
  const flightOffset =
    env.elevation_reference === "ellipsoid" ? 0 : (env.geoid_undulation_m ?? 0);
  const launch = useMemo(
    () =>
      Cesium.Cartesian3.fromDegrees(
        env.longitude,
        env.latitude,
        env.elevation + flightOffset,
      ),
    [env.longitude, env.latitude, env.elevation, flightOffset],
  );
  const station = result ? result.design.ground_station : groundStation;
  const ground = useMemo(
    () =>
      station
        ? Cesium.Cartesian3.fromDegrees(
            station.longitude,
            station.latitude,
            (station.elevation_m ?? env.elevation) + flightOffset,
          )
        : undefined,
    [station, env.elevation, flightOffset],
  );
  const meshLines = useMemo(
    () => (showGrid && grid ? terrainWire(grid, terrainOffset) : []),
    [grid, terrainOffset, showGrid],
  );
  const trajectory = useMemo(() => {
    try {
      const path = result
        ? flightPath(result.telemetry, result.design.environment)
        : [];
      const points = path.map(({ latitude, longitude, height }) =>
        Cesium.Cartesian3.fromDegrees(longitude, latitude, height),
      );
      return { points, error: "" };
    } catch (reason) {
      return { points: [], error: String(reason) };
    }
  }, [result]);
  const secondaryStages = useMemo<SecondaryStageOverlay[]>(() => {
    const stageTracks = result?.multistage?.stages ?? [];
    if (!result || stageTracks.length < 2) return [];
    const runEnv = result.design.environment;
    const offset =
      runEnv.elevation_reference === "ellipsoid"
        ? 0
        : (runEnv.geoid_undulation_m ?? 0);
    return stageTracks.slice(0, -1).flatMap((track) => {
      try {
        const sepSummary = result.summary.stages?.find(
          (st) => st.stage_id === track.stage_id,
        );
        const sepTime = sepSummary?.separation_time_s ?? 0;
        const postRows = track.data.filter((r) => r[0] >= sepTime - 1e-6);
        const rows = postRows.length >= 2 ? postRows : track.data;
        const points = rows.map((r) => {
          const [lat, lon] = flightCoordinates(
            runEnv.latitude,
            runEnv.longitude,
            r[1],
            r[2],
          );
          return Cesium.Cartesian3.fromDegrees(lon, lat, r[3] + offset);
        });
        const impact =
          sepSummary?.landed &&
          sepSummary.impact_latitude != null &&
          sepSummary.impact_longitude != null
            ? Cesium.Cartesian3.fromDegrees(
                sepSummary.impact_longitude,
                sepSummary.impact_latitude,
                (sepSummary.impact_elevation_m ?? 0) + offset,
              )
            : null;
        return [
          {
            stageId: track.stage_id,
            name: track.name,
            order: track.order,
            times: rows.map((r) => r[0]),
            points,
            impact,
          },
        ];
      } catch {
        return [];
      }
    });
  }, [result]);
  const sitePoints = useMemo(
    () => [launch, ...(terrainShape?.points ?? [])],
    [launch, terrainShape],
  );
  const hasTrajectory = trajectory.points.length > 1;
  const allPoints = useMemo(
    () =>
      hasTrajectory
        ? [
            launch,
            ...trajectory.points,
            ...secondaryStages.flatMap((st) => st.points),
          ]
        : sitePoints,
    [hasTrajectory, launch, sitePoints, trajectory, secondaryStages],
  );
  const fittedView = useRef<Cesium.Matrix4 | null>(null);
  const selectedPosition = useMemo(
    () =>
      frame && hasTrajectory
        ? flightPosition(trajectory.points, frame.segment)
        : undefined,
    [frame, hasTrajectory, trajectory],
  );
  const latestPosition = useRef(selectedPosition);
  latestPosition.current = selectedPosition;
  const latestFrame = useRef(frame);
  latestFrame.current = frame;

  useEffect(() => {
    if (mapMode === "result" && resultView > 0) setMode("3D");
    setView("whole");
  }, [mapMode, resultView, setMode]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: attempt explicitly recreates the Cesium viewer after a render failure.
  useEffect(() => {
    if (!container.current) return;
    setReady(false);
    setRenderError("");
    let current: Cesium.Viewer;
    try {
      current = createCesiumViewer(container.current);
    } catch (reason) {
      container.current.replaceChildren();
      reportFrontendError("renderer", reason, "Cesium initialization");
      setRenderError(
        t(
          "지도를 시작할 수 없습니다: {0}. 환경 패널의 좌표 입력은 계속 사용할 수 있습니다.",
          String(reason),
        ),
      );
      return;
    }
    const removeError = current.scene.renderError.addEventListener(
      (_scene: Cesium.Scene, reason: unknown) => {
        reportFrontendError("renderer", reason, "Cesium render");
        setRenderError(t("지도 렌더링 실패: {0}", String(reason)));
      },
    );
    keepMapWithoutStars(current.scene, (reason) =>
      reportFrontendError("renderer", reason, "Cesium star background"),
    );
    const removeRendered = current.scene.postRender.addEventListener(() => {
      current.scene.canvas.dataset.rendered = "true";
    });
    viewer.current = current;
    setReady(true);
    return () => {
      removeError();
      removeRendered();
      marker.current = null;
      viewer.current = null;
      current.destroy();
    };
  }, [attempt]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current) return;
    setTerrainError("");
    setStreamError("");
    setStreamFallback(false);
    let active = true;
    try {
      current.terrainProvider = streamAWS
        ? awsTerrainProvider(
            grid,
            terrainOffset,
            (reason) => {
              if (active) {
                reportFrontendError(
                  "renderer",
                  reason,
                  "AWS terrain streaming",
                );
                setStreamError(
                  t(
                    "AWS 주변 지형 표시 실패: {0}. 저장된 고도 영역은 유지되며, 가져오지 못한 영역은 기준 타원체로 표시됩니다.",
                    String(reason),
                  ),
                );
              }
            },
            () => {
              if (active) setStreamFallback(true);
            },
          )
        : grid
          ? terrainProvider(grid, terrainOffset)
          : new Cesium.EllipsoidTerrainProvider();
    } catch (reason) {
      reportFrontendError("renderer", reason, "Cesium terrain provider");
      current.terrainProvider = new Cesium.EllipsoidTerrainProvider();
      setTerrainError(String(reason));
    }
    current.scene.requestRender();
    return () => {
      active = false;
    };
  }, [grid, terrainOffset, ready, streamAWS]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current || !hasTerrain || mode !== "3D") return;
    const material = terrainMaterial();
    current.scene.globe.material = material;
    current.scene.requestRender();
    return () => {
      if (!current.isDestroyed()) current.scene.globe.material = undefined;
      material.destroy();
    };
  }, [hasTerrain, mode, ready]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current || !pickingSite || mapMode !== "design") return;
    const handler = new Cesium.ScreenSpaceEventHandler(current.scene.canvas);
    handler.setInputAction(
      (event: Cesium.ScreenSpaceEventHandler.PositionedEvent) => {
        const picked = pickLaunchLocation(current, event.position);
        if (!picked) {
          setDataError(
            t(
              "지표면을 선택하세요. 환경 패널에서 위도·경도를 직접 입력할 수도 있습니다.",
            ),
          );
          return;
        }
        setDataError("");
        placeSite(picked.latitude, picked.longitude);
      },
      Cesium.ScreenSpaceEventType.LEFT_CLICK,
    );
    const cancelPicking = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPickingSite(false);
    };
    window.addEventListener("keydown", cancelPicking);
    return () => {
      handler.destroy();
      window.removeEventListener("keydown", cancelPicking);
    };
  }, [ready, pickingSite, mapMode, placeSite, setPickingSite]);

  const follow = useCallback(
    (current: Cesium.Viewer) => {
      const point = latestPosition.current;
      const sample = latestFrame.current;
      if (mode !== "3D" || !point || !sample) return false;
      if (view === "body" && sample.attitude) {
        lookFromBody(current.camera, launch, point, sample.attitude);
      } else if (view === "follow") {
        current.camera.lookAt(
          point,
          new Cesium.HeadingPitchRange(
            Cesium.Math.toRadians(35),
            Cesium.Math.toRadians(-22),
            180,
          ),
        );
        current.camera.lookAtTransform(Cesium.Matrix4.IDENTITY);
      } else return false;
      current.scene.requestRender();
      return true;
    },
    [mode, view, launch],
  );

  const fit = useCallback(() => {
    const current = viewer.current;
    if (!current) return;
    fittedView.current = null;
    holdCameraWhileTerrainLoads(current);
    if (view === "site") return frameMap(current, mode, sitePoints);
    if (follow(current)) return;
    frameMap(
      current,
      mode,
      allPoints,
      hasTrajectory ? "trajectory" : "site",
      view,
    );
    fittedView.current =
      mode === "3D" && hasTrajectory
        ? Cesium.Matrix4.clone(current.camera.viewMatrix)
        : null;
  }, [mode, allPoints, hasTrajectory, view, sitePoints, follow]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: reselecting the same run requests a fresh fit.
  useEffect(() => {
    const current = viewer.current;
    const host = container.current;
    if (!ready || !current || !host) return;
    configureTerrainDetail(current.scene.globe, streamAWS, mode, view);
    const targetMode =
      mode === "2D" ? Cesium.SceneMode.SCENE2D : Cesium.SceneMode.SCENE3D;
    if (current.scene.mode !== targetMode) {
      if (mode === "2D") current.scene.morphTo2D(0);
      else current.scene.morphTo3D(0);
    }
    let pending = true;
    const observer = new ResizeObserver(() => {
      const visible = !!host.clientWidth && !!host.clientHeight;
      current.useDefaultRenderLoop = visible;
      if (!visible) return;
      current.resize();
      // Refit on panel resize until the user navigates away from the flight view.
      if (
        pending ||
        (fittedView.current &&
          Cesium.Matrix4.equalsEpsilon(
            current.camera.viewMatrix,
            fittedView.current,
            Cesium.Math.EPSILON6,
          ))
      ) {
        fit();
        pending = false;
      } else current.scene.requestRender();
    });
    observer.observe(host);
    return () => observer.disconnect();
  }, [mode, ready, fit, resultView, streamAWS, view]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current) return;
    setImageryError("");
    const removeError = attachImageryLayer(
      current,
      imagery,
      vworldKey,
      setImageryError,
    );
    return () => {
      removeError?.();
    };
  }, [imagery, ready, vworldKey]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current) return;
    setDataError(trajectory.error);
    if (current.scene.skyBox) current.scene.skyBox.show = !result;
    marker.current = renderMapEntities(current, {
      replay,
      launch,
      ground,
      grid,
      showGrid,
      meshLines,
      trajectoryPoints: trajectory.points,
      secondaryStages,
      latestPosition: latestPosition.current,
      result,
      flightOffset,
    });
    if (marker.current)
      marker.current.show =
        !inBodyView &&
        (!!modelError || !model.current || !latestFrame.current?.attitude);
  }, [
    replay,
    modelError,
    inBodyView,
    launch,
    ground,
    meshLines,
    trajectory,
    result,
    flightOffset,
    ready,
    showGrid,
    grid,
    secondaryStages,
  ]);

  useEffect(() => {
    const current = viewer.current;
    setModelError("");
    if (
      !ready ||
      !current ||
      !result ||
      mode !== "3D" ||
      !replay?.sixDof ||
      !hasTrajectory ||
      inBodyView
    )
      return;
    const fallback = () =>
      setModelError(t("기체 형상을 표시할 수 없어 위치를 점으로 표시합니다."));
    if (!result.report) {
      fallback();
      return;
    }
    try {
      model.current = createFlightModel(
        current,
        result.design,
        result.report,
        launch,
        fallback,
      );
    } catch (reason) {
      fallback();
      reportFrontendError("renderer", reason, "Flight model");
    }
    return () => {
      model.current?.destroy();
      model.current = null;
    };
  }, [ready, result, mode, replay, hasTrajectory, launch, inBodyView]);

  useEffect(() => {
    const current = viewer.current;
    if (!ready || !current || !marker.current || !selectedPosition || !frame)
      return;
    follow(current);
    const glyph = modelError ? null : model.current;
    marker.current.show = view !== "body" && (!glyph || !frame.attitude);
    glyph?.show(
      frame,
      selectedPosition,
      view === "follow",
      detachedStageCount(result?.summary.stages, frame.time),
    );
    marker.current.position = new Cesium.ConstantPositionProperty(
      selectedPosition,
    );
    const stagePositions = new Map<string, Cesium.Cartesian3>();
    if (result?.summary.stages?.length) {
      const topId = result.summary.stages.at(-1)?.stage_id;
      if (topId) stagePositions.set(topId, selectedPosition);
    }
    for (const st of secondaryStages) {
      const entity = current.entities.getById(`stage-position-${st.stageId}`);
      if (!entity || !st.times.length) continue;
      if (frame.time < st.times[0] - 1e-4) {
        entity.show = false;
        stagePositions.set(st.stageId, selectedPosition);
      } else {
        const clamped = Math.min(frame.time, st.times[st.times.length - 1]);
        const pos = flightPosition(st.points, bracket(st.times, clamped));
        entity.show = true;
        entity.position = new Cesium.ConstantPositionProperty(pos);
        stagePositions.set(st.stageId, pos);
      }
    }
    const tetherTracks = result?.multistage?.tethers ?? [];
    if (result && tetherTracks.length) {
      const sampled = sampleMultistageAt(result.multistage, frame.time);
      tetherTracks.forEach((track, idx) => {
        const id = `tether-line-${idx}`;
        const existing = current.entities.getById(id);
        const tetSummary = result.summary.tethers?.[idx];
        const lowerSummary = result.summary.stages?.find(
          (s) => s.stage_id === track.lower_stage_id,
        );
        const sepTime = lowerSummary?.separation_time_s ?? Infinity;
        const rupturedNow =
          tetSummary?.ruptured &&
          tetSummary.rupture_time_s != null &&
          frame.time > tetSummary.rupture_time_s + 1e-5;
        const pLow = stagePositions.get(track.lower_stage_id);
        const pUp = stagePositions.get(track.upper_stage_id);
        if (frame.time < sepTime - 1e-4 || rupturedNow || !pLow || !pUp) {
          if (existing) existing.show = false;
          return;
        }
        const liveTaut = sampled.tethers[idx]?.taut ?? false;
        const mat = liveTaut
          ? new Cesium.ColorMaterialProperty(
              Cesium.Color.fromCssColorString("#d9381e"),
            )
          : new Cesium.PolylineDashMaterialProperty({
              color: Cesium.Color.fromCssColorString("#5c6b77"),
              dashLength: 8,
            });
        if (!existing) {
          current.entities.add({
            id,
            polyline: {
              positions: [pLow, pUp],
              width: liveTaut ? 3.5 : 1.75,
              material: mat,
              arcType: Cesium.ArcType.NONE,
            },
          });
        } else if (existing.polyline) {
          existing.show = true;
          existing.polyline.positions = new Cesium.ConstantProperty([
            pLow,
            pUp,
          ]);
          existing.polyline.width = new Cesium.ConstantProperty(
            liveTaut ? 3.5 : 1.75,
          );
          existing.polyline.material = mat;
        }
      });
    }
    current.scene.requestRender();
  }, [
    selectedPosition,
    ready,
    frame,
    follow,
    view,
    modelError,
    result,
    secondaryStages,
  ]);

  function selectView(next: FlightView) {
    if (view === next) fit();
    else setView(next);
  }

  const retryViewer = useCallback(() => {
    setReady(false);
    setAttempt((value) => value + 1);
  }, []);

  const heightApproximate =
    env.elevation_reference === "unknown" ||
    grid?.reference === "unknown" ||
    (!!grid &&
      env.elevation_reference !== grid.reference &&
      env.elevation_reference !== "ellipsoid" &&
      grid.reference !== "ellipsoid") ||
    (env.geoid_undulation_m == null &&
      (env.elevation_reference !== "ellipsoid" ||
        (!!grid && grid.reference !== "ellipsoid")));

  return {
    container,
    ready,
    env,
    grid,
    streamAWS,
    terrainRange,
    heightApproximate,
    renderError,
    imageryError,
    terrainError,
    streamError,
    streamFallback,
    dataError,
    view,
    selectView,
    modelError,
    frameSite: () => selectView("site"),
    frameAll: () => selectView("whole"),
    retryViewer,
  };
}
