import { t } from "./lib/i18n.ts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import { checkElevation, desktopApi } from "./lib/bridge";
import type { ElevationCheck } from "./lib/bridge";
import { editDesign, placeLaunchSite } from "./lib/edit";
import { previewQueue } from "./lib/preview";
import {
  defaultTerrainRequest,
  launchElevationIssue,
  terrainMatchesSite,
} from "./lib/terrain";
import type { RocketDesign, TerrainRequest, WeatherRequest } from "./lib/types";
import { applyAutomaticWeather, automaticWeatherRequest } from "./lib/weather";
import type { Workspace } from "./workspaceContexts";

interface UseEnvironmentSyncOptions {
  initial: RocketDesign;
  environment: RocketDesign["environment"];
  latest: MutableRefObject<RocketDesign>;
  change: Workspace["change"];
  /** Applies fetched data without adding an undo step. */
  applyAutomatic: (update: (design: RocketDesign) => RocketDesign) => void;
  setMapMode: Dispatch<SetStateAction<"design" | "result">>;
  setPickingSite: Dispatch<SetStateAction<boolean>>;
  act: Workspace["act"];
  fieldIssue: Workspace["fieldIssue"];
  weatherProblem: string;
}

function initialTerrainSource(
  design: RocketDesign,
): NonNullable<TerrainRequest["provider"]> {
  return design.environment.terrain?.provider === "unknown"
    ? "local"
    : design.environment.terrain?.provider || "aws";
}

export function useEnvironmentSync({
  initial,
  environment,
  latest,
  change,
  applyAutomatic,
  setMapMode,
  setPickingSite,
  act,
  fieldIssue,
  weatherProblem,
}: UseEnvironmentSyncOptions) {
  const elevationIssue = launchElevationIssue(environment);
  const [elevation, setElevation] = useState<ElevationCheck | null>(null);
  const [terrainBusy, setTerrainBusy] = useState(false);
  const [terrainArea, setTerrainArea] = useState({
    radius_m: 1000,
    spacing_m: 30,
  });
  const [terrainAutoBusy, setTerrainAutoBusy] = useState(false);
  const [terrainAutoError, setTerrainAutoError] = useState("");
  const [terrainSource, setTerrainSource] = useState<
    NonNullable<TerrainRequest["provider"]>
  >(() => initialTerrainSource(initial));
  const pendingTerrain = useRef(false);
  const [vworldKey, setVworldKey] = useState("");

  useEffect(() => {
    let active = true;
    setElevation(null);
    void checkElevation(environment)
      .then((value) => {
        if (active) setElevation(value);
      })
      .catch((error) => {
        if (active)
          setElevation({
            status: "unverified",
            message: String(error),
            difference_m: null,
            ground_elevation_m: null,
          });
      });
    return () => {
      active = false;
    };
  }, [environment]);

  const placeSite = useCallback(
    (latitude: number, longitude: number) => {
      change((old) => placeLaunchSite(old, latitude, longitude));
      setMapMode("design");
      setPickingSite(false);
    },
    [change, setMapMode, setPickingSite],
  );

  const autoTerrain = useMemo(
    () =>
      previewQueue(
        async (area: TerrainRequest | null) => {
          if (!area) return null;
          setTerrainAutoBusy(true);
          setTerrainAutoError("");
          try {
            return {
              area,
              grid: await (
                await desktopApi()
              ).get_terrain(JSON.stringify(area)),
            };
          } finally {
            setTerrainAutoBusy(false);
          }
        },
        (response) => {
          if (!response) return;
          applyAutomatic((old) =>
            old.environment.terrain ||
            !terrainMatchesSite(old.environment, response.area)
              ? old
              : editDesign(old, ["environment"], {
                  ...old.environment,
                  terrain: response.grid,
                  terrain_mode: "terrain",
                }),
          );
        },
        () =>
          setTerrainAutoError(
            t(
              "AWS 기본 지형을 가져오지 못했습니다. 네트워크를 확인하고 다시 가져오거나 다른 소스를 선택하세요.",
            ),
          ),
        600,
      ),
    [applyAutomatic],
  );

  const { latitude, longitude, datum, terrain } = environment;
  useEffect(() => {
    setTerrainAutoError("");
    autoTerrain.push(
      terrainSource === "aws"
        ? defaultTerrainRequest(
            { latitude, longitude, datum, terrain },
            terrainArea.radius_m,
            terrainArea.spacing_m,
          )
        : null,
    );
  }, [
    autoTerrain,
    terrainSource,
    latitude,
    longitude,
    datum,
    terrain,
    terrainArea.radius_m,
    terrainArea.spacing_m,
  ]);
  useEffect(() => () => autoTerrain.dispose(), [autoTerrain]);

  const autoWeather = useMemo(
    () =>
      previewQueue(
        async (request: WeatherRequest | null) => {
          if (!request) return null;
          return {
            request,
            profile: await (
              await desktopApi()
            ).get_weather(JSON.stringify(request)),
          };
        },
        (response) => {
          if (!response) return;
          const current = latest.current;
          if (
            applyAutomaticWeather(
              current,
              response.request,
              response.profile,
            ) === current
          )
            return;
          applyAutomatic((old) =>
            applyAutomaticWeather(old, response.request, response.profile),
          );
          fieldIssue("weather", "");
        },
        (error) =>
          fieldIssue(
            "weather",
            t(
              "기상 자동 갱신 실패: {0} 시각 · 기상에서 다시 가져오세요.",
              error instanceof Error ? error.message : String(error),
            ),
          ),
        600,
      ),
    [applyAutomatic, fieldIssue, latest],
  );

  const weatherQuery = JSON.stringify(automaticWeatherRequest(environment));
  useEffect(() => {
    fieldIssue("weather", "");
    autoWeather.push(JSON.parse(weatherQuery));
  }, [autoWeather, weatherQuery, fieldIssue]);
  useEffect(() => () => autoWeather.dispose(), [autoWeather]);

  const loadTerrain: Workspace["loadTerrain"] = useCallback(
    (options, local) =>
      act(async () => {
        if (pendingTerrain.current) return;
        autoTerrain.push(null);
        setTerrainAutoError("");
        const currentEnvironment = latest.current.environment;
        if (currentEnvironment.datum !== "WGS84")
          throw new Error(
            t(
              "지형 조회 전에 좌표 기준을 WGS84로 지정해 주세요. 기존 좌표는 자동 변환하지 않습니다.",
            ),
          );
        setTerrainBusy(true);
        pendingTerrain.current = true;
        try {
          const api = await desktopApi();
          const area = {
            ...options,
            latitude: currentEnvironment.latitude,
            longitude: currentEnvironment.longitude,
          };
          const grid = local
            ? await api.select_terrain_file(JSON.stringify({ ...local, area }))
            : await api.get_terrain(JSON.stringify(area));
          if (!grid) return;
          if (latest.current.environment !== currentEnvironment)
            throw new Error(
              t(
                "조회 중 발사 환경이 변경되어 지형을 적용하지 않았습니다. 다시 가져오세요.",
              ),
            );
          change((old) =>
            editDesign(old, ["environment"], {
              ...old.environment,
              terrain: grid,
              terrain_mode: "terrain",
            }),
          );
          setMapMode("design");
        } finally {
          pendingTerrain.current = false;
          setTerrainBusy(false);
        }
      }, "terrain"),
    [act, autoTerrain, change, latest, setMapMode],
  );

  const changeTerrainSource = useCallback(
    (source: NonNullable<TerrainRequest["provider"]>) => {
      setTerrainSource(source);
      if (
        source === "aws" &&
        latest.current.environment.terrain &&
        latest.current.environment.terrain.provider !== "aws"
      )
        void loadTerrain({ provider: "aws", ...terrainArea });
    },
    [latest, loadTerrain, terrainArea],
  );

  /** Undo can bring back terrain from another source than the selected one. */
  const { provider } = terrain ?? {};
  useEffect(() => {
    if (provider) setTerrainSource(provider === "unknown" ? "local" : provider);
  }, [provider]);

  const resetForDesign = useCallback(
    (value: RocketDesign) => {
      autoTerrain.push(null);
      autoWeather.push(null);
      setTerrainSource(initialTerrainSource(value));
    },
    [autoTerrain, autoWeather],
  );

  const weatherBusy = weatherQuery !== "null" && !weatherProblem;

  return {
    elevation,
    elevationIssue,
    weatherBusy,
    terrainBusy,
    terrainAutoBusy,
    terrainSource,
    changeTerrainSource,
    terrainAutoError,
    terrainArea,
    setTerrainArea,
    loadTerrain,
    vworldKey,
    setVworldKey,
    placeSite,
    resetForDesign,
  };
}
