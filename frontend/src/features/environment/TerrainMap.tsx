import { t } from "../../lib/i18n";
import { useCallback, useEffect, useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { runStateLabels } from "../../lib/telemetry";
import { useEnvironment, usePlayback, useSimulation } from "../../workspace";
import type { MapImagery } from "./cesiumScene";
import { useCesiumMap } from "./useCesiumMap";
import { phases } from "../../lib/replay";
import "./replayMap.css";

export function TerrainMap() {
  const w = { ...useEnvironment(), ...useSimulation(), ...usePlayback() };
  const [mode, setMode] = useState<"2D" | "3D">("3D");
  const [imagery, setImagery] = useState<MapImagery>("none");
  const [vworldDraft, setVworldDraft] = useState(w.vworldKey);
  const [showGrid, setShowGrid] = useState(false);
  const [pickingGround, setPickingGround] = useState(false);
  const picking = w.pickingSite || pickingGround;
  const { edit, groundStation } = w;
  const placeGround = useCallback(
    (latitude: number, longitude: number) => {
      edit(["ground_station"], { ...groundStation, latitude, longitude });
      setPickingGround(false);
    },
    [edit, groundStation],
  );
  // Choosing the launch point from another panel ends the other choice.
  useEffect(() => {
    if (w.pickingSite) setPickingGround(false);
  }, [w.pickingSite]);

  const result = w.mapMode === "result" ? w.result : null;
  const waiting = w.mapMode === "result" && !result;

  const map = useCesiumMap({
    environment: w.environment,
    groundStation: w.groundStation,
    result,
    mapMode: w.mapMode,
    resultView: w.resultView,
    terrainSource: w.terrainSource,
    vworldKey: w.vworldKey,
    pickingSite: picking,
    frame: result ? w.frame : null,
    replay: result ? w.replay : null,
    placeSite: pickingGround ? placeGround : w.placeSite,
    setPickingSite: pickingGround ? setPickingGround : w.setPickingSite,
    mode,
    setMode,
    imagery,
    showGrid,
  });

  const { env, grid, streamAWS } = map;

  return (
    <section className="view-panel" data-flight={!!result}>
      <div className="panel-toolbar">
        <label>
          {t("표시 자료")}{" "}
          <select
            value={w.mapMode}
            onChange={(event) => {
              w.setPickingSite(false);
              setPickingGround(false);
              w.setMapMode(
                event.target.value === "result" ? "result" : "design",
              );
            }}
          >
            <option value="design">{t("편집 중인 발사장")}</option>
            <option value="result" disabled={!w.result}>
              {t("선택 실행 결과")}
            </option>
          </select>
        </label>
        <fieldset className="segmented" aria-label={t("지도 보기")}>
          {(["2D", "3D"] as const).map((view) => (
            <button
              type="button"
              key={view}
              aria-pressed={mode === view}
              onClick={() => {
                map.frameAll();
                setMode(view);
              }}
            >
              {view}
            </button>
          ))}
        </fieldset>
        <button type="button" disabled={!map.ready} onClick={map.frameSite}>
          {t("발사장 맞춤")}
        </button>
        {result && (
          <button
            type="button"
            disabled={!map.ready}
            aria-pressed={map.view === "whole"}
            onClick={map.frameAll}
          >
            {t("전체 궤적")}
          </button>
        )}
        <label>
          <input
            type="checkbox"
            checked={showGrid}
            onChange={(event) => setShowGrid(event.target.checked)}
          />{" "}
          {t("고도 격자")}
        </label>
        <button
          type="button"
          aria-pressed={w.pickingSite}
          onClick={() => {
            w.setMapMode("design");
            w.setPickingSite(!w.pickingSite);
          }}
        >
          {w.pickingSite ? t("선택 취소 · Esc") : t("발사점 선택")}
        </button>
        <button
          type="button"
          aria-pressed={pickingGround}
          onClick={() => {
            w.setMapMode("design");
            w.setPickingSite(false);
            setPickingGround(!pickingGround);
          }}
        >
          {pickingGround ? t("선택 취소 · Esc") : t("지상국 위치 선택")}
        </button>
        <label>
          {t("배경 지도")}{" "}
          <select
            value={imagery}
            onChange={(event) => {
              const value = event.target.value;
              if (value !== "none" && value !== "osm" && value !== "vworld")
                return;
              setImagery(value);
              if (value === "vworld")
                void w.act(async () => {
                  await (await desktopApi()).open_terrain_portal("vworld");
                });
            }}
          >
            <option value="none">{t("없음")}</option>
            <option value="osm">OpenStreetMap</option>
            <option value="vworld">{t("VWorld · 위성영상 · API 키")}</option>
          </select>
        </label>
        {imagery === "vworld" && (
          <>
            <label>
              {t("VWorld API 키")}{" "}
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                maxLength={256}
                value={vworldDraft}
                onChange={(event) => setVworldDraft(event.target.value)}
              />
            </label>
            <button
              type="button"
              disabled={!vworldDraft.trim()}
              onClick={() => w.setVworldKey(vworldDraft.trim())}
            >
              {t("연결")}
            </button>
            <button
              type="button"
              onClick={() =>
                void w.act(async () => {
                  await (await desktopApi()).open_terrain_portal("vworld");
                })
              }
            >
              {t("키 발급 사이트")}
            </button>
          </>
        )}
      </div>
      {result && w.replay && (
        <div className="camera-tools">
          {mode === "3D" && (
            <fieldset className="segmented" aria-label={t("비행 시점")}>
              {(["side", "overhead", "follow", "body"] as const).map(
                (key, i) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={map.view === key}
                    disabled={
                      !map.ready || (key === "body" && !w.frame?.attitude)
                    }
                    onClick={() => map.selectView(key)}
                  >
                    {[t("측면"), t("상공"), t("기체 추적"), t("기체 시점")][i]}
                  </button>
                ),
              )}
            </fieldset>
          )}
          <div className="phase-key">
            {w.replay.sections.map((s) => (
              <button
                key={s.start}
                type="button"
                onClick={() => w.setTime(s.start)}
                aria-current={w.frame?.phase === s.phase ? "step" : undefined}
              >
                <svg width="21" height="8" aria-hidden="true">
                  <line
                    x1="0"
                    y1="4"
                    x2="21"
                    y2="4"
                    stroke={phases[s.phase].color}
                    strokeDasharray={phases[s.phase].dash || undefined}
                    strokeWidth="3"
                  />
                </svg>
                {t(phases[s.phase].label)}
              </button>
            ))}
          </div>
        </div>
      )}
      {imagery === "vworld" && (
        <p className="caption">
          {t(
            "키는 현재 앱 메모리에서만 사용합니다. VWorld에서 등록한 서비스 URL·허용 도메인과 이 앱의 실행 주소가 맞아야 합니다.",
          )}
        </p>
      )}
      {w.pickingSite && (
        <p className="notice" role="status">
          {t(
            "지표면을 클릭하면 발사점으로 지정합니다. 발사 고도는 유지됩니다. 취소: Esc.",
          )}
        </p>
      )}
      {pickingGround && (
        <p className="notice" role="status">
          {t("지표면을 클릭하면 지상국 위치로 지정합니다. 취소: Esc.")}
        </p>
      )}
      {[
        map.renderError,
        map.modelError,
        map.imageryError,
        map.terrainError,
        map.streamError,
        map.dataError,
        w.terrainAutoError,
      ]
        .filter(Boolean)
        .map((message) => (
          <p className="notice warning" role="status" key={message}>
            {message}
          </p>
        ))}
      {map.renderError && (
        <button type="button" onClick={map.retryViewer}>
          {t("지도 다시 시작")}
        </button>
      )}
      {waiting && (
        <p className="empty" role="status">
          {w.selectedRun
            ? t(
                "실행 {0} · {1}{2}",
                w.selectedRun.slice(0, 8),
                t(runStateLabels[w.selectedRunState ?? ""] || "상태 확인 중"),
                w.selectedRunState === "succeeded"
                  ? t(" · 궤적 불러오는 중…")
                  : "",
              )
            : t("실행 이력에서 결과를 선택하세요.")}
        </p>
      )}
      {w.terrainBusy && (
        <p className="caption map-status" role="status">
          {t("AWS/선택한 소스의 계산용 고도를 가져오는 중…")}
        </p>
      )}
      <div className="flight-viewport" hidden={waiting}>
        <div
          ref={map.container}
          className="map-host"
          hidden={waiting}
          data-picking={picking}
          role="img"
          aria-label={t("발사장 지형과 비행 궤적")}
        />
        {result && w.frame && (
          <div className="flight-hud">
            {w.time >= result.summary.end_time_s && (
              <span>
                {result.summary.landed ? t("예측 착륙") : t("계산 종료")}
              </span>
            )}
            <span>{w.time.toFixed(2)} s</span>
            <span>{w.frame.values.altitude_agl_m.toFixed(1)} m AGL</span>
            <span>{w.frame.values.speed_m_s.toFixed(1)} m/s</span>
            {result.summary.landed && w.time >= result.summary.end_time_s && (
              <span>
                {t("발사점에서 수평 거리")}{" "}
                {Math.hypot(w.frame.values.x_m, w.frame.values.y_m).toFixed(1)}{" "}
                m
              </span>
            )}
            {w.frame.canopies > 0 && (
              <span>{t("낙하산 {0}개 전개", w.frame.canopies)}</span>
            )}
            {mode === "3D" &&
              w.frame.attitude &&
              map.view !== "body" &&
              !map.modelError && <small>{t("기체 확대 표시")}</small>}
          </div>
        )}
        {result && map.view === "body" && (
          <div className="body-sight" aria-hidden="true">
            ＋
          </div>
        )}
      </div>
      {!waiting && (
        <details className="map-info">
          <summary>
            {t(
              "지도 정보 · 도움말{0}{1}",
              map.streamFallback ? t(" · 일부 낮은 해상도 지형") : "",
              map.heightApproximate ? t(" · 고도 기준 미확인") : "",
            )}
          </summary>
          {result && (
            <p className="caption" role="status">
              {t(
                "실행 {0} · {1} 궤적 · 선택 시간 {2} s · 당시 발사 환경·고도 자료 사용{3}",
                result.runId.slice(0, 8),
                mode,
                w.time.toFixed(2),
                result.telemetry.decimated ? t(" · 간추린 궤적") : "",
              )}
            </p>
          )}
          <p className="caption">
            {env.latitude.toFixed(5)}°, {env.longitude.toFixed(5)}° ·{" "}
            {map.terrainError
              ? t("3D 지형 사용 불가 · 타원체 표면 표시")
              : grid
                ? t(
                    "{0}{1} · 고도 {2} · 표본 간격 {3} m · {4}",
                    mode === "3D" ? t("3D 지형 · 높이 배율 1× · ") : "",
                    grid.source.split(";")[0],
                    map.terrainRange,
                    grid.sampling_distance_m.toFixed(0),
                    streamAWS
                      ? t("경계 밖 AWS 참고 지형")
                      : t("격자 밖 기준 타원체"),
                  )
                : streamAWS
                  ? t("AWS 주변 지형 · 계산용 고도 영역 없음")
                  : t("고도 자료 없음 · 타원체 표면 표시")}
            {map.heightApproximate
              ? t(" · 고도 기준/N 미확인: 3D 절대 높이는 근사 표시")
              : ""}
          </p>
          {streamAWS && (
            <p className="caption">
              {t(
                "AWS 실제 고도 · 높이 배율 1×. 경계 안은 저장된 계산용 고도, 경계 밖은 주변 지형 표시입니다. 사진처럼 보이는 표면은 VWorld 위성영상을 추가하세요.",
              )}
            </p>
          )}
          {streamAWS && map.streamFallback && (
            <p className="caption" role="status">
              {t(
                "일부 AWS 주변 지형은 정상적인 낮은 해상도 자료로 표시합니다. 저장된 계산용 고도는 유지됩니다.",
              )}
            </p>
          )}
          {imagery === "none" && (
            <p className="caption">
              {t(
                "배경 지도 꺼짐 · 도로·지명은 OpenStreetMap, 위성영상은 VWorld를 선택하세요.",
              )}
            </p>
          )}
          {!grid && !streamAWS && (
            <p className={mode === "3D" ? "notice" : "caption"} role="status">
              {t(
                "고도 자료가 없어 산·계곡이 표시되지 않습니다. 발사 환경 → 위치·지형에서 고도 자료를 가져오세요. 온라인 배경 지도에는 지형 높이가 포함되지 않습니다.",
              )}
            </p>
          )}
          <p className="caption">
            {t(
              "드래그로 이동하고 휠로 확대·축소합니다. 3D에서는 Ctrl을 누른 채 드래그하거나 마우스 가운데 버튼으로 드래그해 시점을 조절합니다.",
            )}{" "}
            {result
              ? t(
                  "‘전체 궤적’을 누르면 비행 경로가 한 화면에 들어옵니다. 3D에서는 경로를 옆에서 볼 수 있습니다.",
                )
              : t("‘발사장 맞춤’을 누르면 발사장 주변이 보입니다.")}
          </p>
          {result?.summary.landed && (
            <p className="caption">
              {t(
                "예측 착륙 {0}°, {1}° · {2}",
                result.summary.impact_latitude?.toFixed(6),
                result.summary.impact_longitude?.toFixed(6),
                result.summary.ground_model === "terrain"
                  ? t("지형 지면")
                  : t("발사 고도 평면"),
              )}
            </p>
          )}
        </details>
      )}
    </section>
  );
}
