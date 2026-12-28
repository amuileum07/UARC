import { t } from "../../lib/i18n";
import { NumberField } from "../../components/Fields";
import { useEnvironment } from "../../workspace";
import { TerrainSources } from "./TerrainSources";
import { terrainReferences } from "../../lib/terrain";
import { SiteSearch } from "./SiteSearch";
import { WeatherEditor } from "./Weather";
import { ConfigFields } from "../../components/ConfigFields";

export function EnvironmentEditor() {
  const w = useEnvironment();
  const [tab, setTab] = useState<"site" | "weather">("site");
  const env = w.environment;
  return (
    <div className="panel scroll">
      <p className="eyebrow">LAUNCH ENVIRONMENT</p>
      <h2>{t("발사장 · 환경")}</h2>
      <fieldset className="segmented" aria-label={t("발사 환경 설정")}>
        <button
          type="button"
          aria-pressed={tab === "site"}
          onClick={() => setTab("site")}
        >
          {t("위치 · 지형")}
        </button>
        <button
          type="button"
          aria-pressed={tab === "weather"}
          onClick={() => setTab("weather")}
        >
          {t("시각 · 기상")}
        </button>
      </fieldset>
      <div hidden={tab !== "site"}>
        <SiteSearch />
        <h3>{t("발사 위치")}</h3>
        <NumberField
          label={t("위도")}
          unit="°"
          value={env.latitude}
          onChange={(v) => w.edit(["environment", "latitude"], v)}
        />
        <NumberField
          label={t("경도")}
          unit="°"
          value={env.longitude}
          onChange={(v) => w.edit(["environment", "longitude"], v)}
        />
        <label className="field">
          {t("좌표 기준")}
          <select
            value={env.datum || "SIRGAS2000"}
            onChange={(e) => w.edit(["environment", "datum"], e.target.value)}
          >
            {["WGS84", "SIRGAS2000", "NAD83", "SAD69"].map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <p className="muted">
          {t("좌표 기준 선택은 변환이 아닙니다. 입력 좌표에 맞게 지정하세요.")}
        </p>
        <label className="field">
          {t("발사 고도 설정")}
          <select
            value={env.elevation_mode || "manual"}
            onChange={(e) =>
              w.edit(["environment", "elevation_mode"], e.target.value)
            }
          >
            <option value="terrain">{t("지형 + 발사대 · 자동")}</option>
            <option value="manual">{t("수동 입력 · 측량 고도")}</option>
          </select>
        </label>
        <NumberField
          label={t("발사 고도")}
          unit="m"
          value={env.elevation}
          readOnly={env.elevation_mode === "terrain"}
          onChange={(v) => w.edit(["environment", "elevation"], v)}
        />
        <label className="field">
          {t("수직 고도 기준")}
          <select
            value={env.elevation_reference || "unknown"}
            disabled={env.elevation_mode === "terrain"}
            onChange={(e) =>
              w.edit(["environment", "elevation_reference"], e.target.value)
            }
          >
            {Object.entries(terrainReferences).map(([value, label]) => (
              <option key={value} value={value}>
                {t(label)}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label={t("발사대 높이")}
          unit="m"
          value={env.pad_height_m || 0}
          onChange={(v) => w.edit(["environment", "pad_height_m"], v)}
        />
        <p className="muted">
          {t(
            "구조물·기단 위에서 발사하면 그 높이도 발사대 높이에 더하세요. 지도 고도에 이미 포함된 높이는 중복해서 더하지 마세요.",
          )}
        </p>
        {env.elevation_mode === "terrain" && (
          <p role="status">
            {w.elevationIssue ||
              t("발사 고도와 기준을 지형 + 발사대 높이에 자동으로 맞춥니다.")}
          </p>
        )}
        {w.weatherBusy && (
          <p role="status">
            {t(
              "변경된 발사 위치·고도·시각의 기상을 자동으로 갱신하고 있습니다…",
            )}
          </p>
        )}
        {w.weatherProblem && (
          <p className="notice warning" role="status">
            {w.weatherProblem}
          </p>
        )}
        <NumberField
          label={t("고도 경고 허용차")}
          unit="m"
          value={env.elevation_tolerance_m ?? 15}
          onChange={(v) => w.edit(["environment", "elevation_tolerance_m"], v)}
        />
        <label className="check">
          <input
            type="checkbox"
            checked={env.geoid_undulation_m != null}
            onChange={(e) =>
              w.edit(
                ["environment", "geoid_undulation_m"],
                e.target.checked ? 0 : null,
              )
            }
          />{" "}
          {t("지오이드 기복 N 직접 지정")}
        </label>
        {env.geoid_undulation_m != null && (
          <NumberField
            label={t("지오이드 기복 N")}
            unit="m"
            value={env.geoid_undulation_m}
            onChange={(v) => w.edit(["environment", "geoid_undulation_m"], v)}
          />
        )}
        <p className="muted">
          {t(
            "h = H + N. 다른 수직 기준을 비교할 때 해당 장소의 N이 필요합니다.",
          )}
        </p>
        <TerrainSources />
        {w.elevation && (
          <div
            className={`notice ${w.elevation.status === "warning" ? "warning" : ""}`}
            role="status"
          >
            <strong>
              {
                {
                  ok: t("고도 비교 통과"),
                  warning: t("고도 차이 경고"),
                  unverified: t("고도 미검증"),
                }[w.elevation.status]
              }
            </strong>
            <p>{w.elevation.message}</p>
            {w.elevation.ground_elevation_m != null && (
              <p>
                {t(
                  "지표면 {0} m · 차이 {1} m",
                  w.elevation.ground_elevation_m.toFixed(2),
                  w.elevation.difference_m?.toFixed(2),
                )}
              </p>
            )}
          </div>
        )}
        <label className="field">
          {t("지면 모델")}
          <select
            value={env.terrain_mode || "flat"}
            onChange={(e) =>
              w.edit(["environment", "terrain_mode"], e.target.value)
            }
          >
            <option value="flat">{t("발사 고도 평면")}</option>
            <option value="terrain">
              {t("지형 충돌 · RocketPy 1.13 전용")}
            </option>
          </select>
        </label>
        <details>
          <summary>{t("대기 계산 범위 · 중력")}</summary>
          <ConfigFields
            schemaName="EnvironmentConfig"
            object={env}
            path={["environment"]}
            only={["gravity", "max_expected_height"]}
          />
          <p className="muted">
            {t(
              "중력을 자동으로 두면 위도·고도에 따른 모델을 사용합니다. 대기 계산 상한은 발사 고도보다 높게 지정하세요.",
            )}
          </p>
        </details>
      </div>
      <div hidden={tab !== "weather"}>
        <p className="muted">
          {t(
            "발사장 {0}°, {1}° · {2} m",
            env.latitude.toFixed(5),
            env.longitude.toFixed(5),
            env.elevation.toFixed(1),
          )}
        </p>
        <WeatherEditor />
      </div>
    </div>
  );
}
import { useState } from "react";
