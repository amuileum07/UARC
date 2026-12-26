import { useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { runStateLabels } from "../../lib/telemetry";
import { useEnvironment, usePlayback, useSimulation } from "../../workspace";
import type { MapImagery } from "./cesiumScene";
import { useCesiumMap } from "./useCesiumMap";

export function TerrainMap() {
  const w = { ...useEnvironment(), ...useSimulation(), ...usePlayback() };
  const [mode, setMode] = useState<"2D" | "3D">("3D");
  const [imagery, setImagery] = useState<MapImagery>("none");
  const [vworldDraft, setVworldDraft] = useState(w.vworldKey);
  const [showGrid, setShowGrid] = useState(false);

  const result = w.mapMode === "result" ? w.result : null;
  const waiting = w.mapMode === "result" && !result;

  const map = useCesiumMap({
    environment: w.environment,
    result,
    mapMode: w.mapMode,
    resultView: w.resultView,
    terrainSource: w.terrainSource,
    vworldKey: w.vworldKey,
    pickingSite: w.pickingSite,
    time: w.time,
    placeSite: w.placeSite,
    setPickingSite: w.setPickingSite,
    mode,
    setMode,
    imagery,
    showGrid,
  });

  const { env, grid, streamAWS } = map;

  return (
    <section className="view-panel">
      <div className="panel-toolbar">
        <label>
          표시 자료{" "}
          <select
            value={w.mapMode}
            onChange={(event) => {
              w.setPickingSite(false);
              w.setMapMode(
                event.target.value === "result" ? "result" : "design",
              );
            }}
          >
            <option value="design">편집 중인 발사장</option>
            <option value="result" disabled={!w.result}>
              선택 실행 결과
            </option>
          </select>
        </label>
        <fieldset className="segmented" aria-label="지도 보기">
          {(["2D", "3D"] as const).map((view) => (
            <button
              type="button"
              key={view}
              aria-pressed={mode === view}
              onClick={() => setMode(view)}
            >
              {view}
            </button>
          ))}
        </fieldset>
        <button type="button" disabled={!map.ready} onClick={map.frameSite}>
          발사장 맞춤
        </button>
        {result && (
          <button type="button" disabled={!map.ready} onClick={map.frameAll}>
            전체 궤적
          </button>
        )}
        <label>
          <input
            type="checkbox"
            checked={showGrid}
            onChange={(event) => setShowGrid(event.target.checked)}
          />{" "}
          고도 격자
        </label>
        <button
          type="button"
          aria-pressed={w.pickingSite}
          onClick={() => {
            w.setMapMode("design");
            w.setPickingSite(!w.pickingSite);
          }}
        >
          {w.pickingSite ? "선택 취소 · Esc" : "발사점 선택"}
        </button>
        <label>
          배경 지도{" "}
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
            <option value="none">없음</option>
            <option value="osm">OpenStreetMap</option>
            <option value="vworld">VWorld · 위성영상 · API 키</option>
          </select>
        </label>
        {imagery === "vworld" && (
          <>
            <label>
              VWorld API 키{" "}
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
              연결
            </button>
            <button
              type="button"
              onClick={() =>
                void w.act(async () => {
                  await (await desktopApi()).open_terrain_portal("vworld");
                })
              }
            >
              키 발급 사이트
            </button>
          </>
        )}
      </div>
      {imagery === "vworld" && (
        <p className="caption">
          키는 현재 앱 메모리에서만 사용합니다. VWorld에서 등록한 서비스
          URL·허용 도메인과 이 앱의 실행 주소가 맞아야 합니다.
        </p>
      )}
      {w.pickingSite && (
        <p className="notice" role="status">
          지표면을 클릭하면 발사점으로 지정합니다. 발사 고도는 유지됩니다. 취소:
          Esc.
        </p>
      )}
      {[
        map.renderError,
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
          지도 다시 시작
        </button>
      )}
      {waiting && (
        <p className="empty" role="status">
          {w.selectedRun
            ? `실행 ${w.selectedRun.slice(0, 8)} · ${runStateLabels[w.selectedRunState ?? ""] || "상태 확인 중"}${w.selectedRunState === "succeeded" ? " · 궤적 불러오는 중…" : ""}`
            : "실행 이력에서 결과를 선택하세요."}
        </p>
      )}
      {w.terrainBusy && (
        <p className="caption map-status" role="status">
          AWS/선택한 소스의 계산용 고도를 가져오는 중…
        </p>
      )}
      <div
        ref={map.container}
        className="map-host"
        hidden={waiting}
        data-picking={w.pickingSite}
        role="img"
        aria-label="발사장 지형과 비행 궤적"
      />
      {!waiting && (
        <details className="map-info">
          <summary>
            지도 정보 · 도움말
            {map.streamFallback ? " · 일부 낮은 해상도 지형" : ""}
            {map.heightApproximate ? " · 고도 기준 미확인" : ""}
          </summary>
          {result && (
            <p className="caption" role="status">
              실행 {result.runId.slice(0, 8)} · {mode} 궤적 · 선택 시간{" "}
              {w.time.toFixed(2)} s · 당시 발사 환경·고도 자료 사용
              {result.telemetry.decimated ? " · 간추린 궤적" : ""}
            </p>
          )}
          <p className="caption">
            {env.latitude.toFixed(5)}°, {env.longitude.toFixed(5)}° ·{" "}
            {map.terrainError
              ? "3D 지형 사용 불가 · 타원체 표면 표시"
              : grid
                ? `${mode === "3D" ? "3D 지형 · 높이 배율 1× · " : ""}${grid.source.split(";")[0]} · 고도 ${map.terrainRange} · 표본 간격 ${grid.sampling_distance_m.toFixed(0)} m · ${streamAWS ? "경계 밖 AWS 참고 지형" : "격자 밖 기준 타원체"}`
                : streamAWS
                  ? "AWS 주변 지형 · 계산용 고도 영역 없음"
                  : "고도 자료 없음 · 타원체 표면 표시"}
            {map.heightApproximate
              ? " · 고도 기준/N 미확인: 3D 절대 높이는 근사 표시"
              : ""}
          </p>
          {streamAWS && (
            <p className="caption">
              AWS 실제 고도 · 높이 배율 1×. 경계 안은 저장된 계산용 고도, 경계
              밖은 주변 지형 표시입니다. 사진처럼 보이는 표면은 VWorld
              위성영상을 추가하세요.
            </p>
          )}
          {streamAWS && map.streamFallback && (
            <p className="caption" role="status">
              일부 AWS 주변 지형은 정상적인 낮은 해상도 자료로 표시합니다.
              저장된 계산용 고도는 유지됩니다.
            </p>
          )}
          {imagery === "none" && (
            <p className="caption">
              배경 지도 꺼짐 · 도로·지명은 OpenStreetMap, 위성영상은 VWorld를
              선택하세요.
            </p>
          )}
          {!grid && !streamAWS && (
            <p className={mode === "3D" ? "notice" : "caption"} role="status">
              고도 자료가 없어 산·계곡이 표시되지 않습니다. 발사 환경 →
              위치·지형에서 고도 자료를 가져오세요. 온라인 배경 지도에는 지형
              높이가 포함되지 않습니다.
            </p>
          )}
          <p className="caption">
            이동: 드래그 · 확대/축소: 휠 · 3D 회전/기울기: Ctrl+드래그 또는
            가운데 버튼. 시점은 발사장 맞춤으로 복원합니다.
          </p>
          {result?.summary.landed && (
            <p className="caption">
              예측 착륙 {result.summary.impact_latitude?.toFixed(6)}°,{" "}
              {result.summary.impact_longitude?.toFixed(6)}° ·{" "}
              {result.summary.ground_model === "terrain"
                ? "지형 지면"
                : "발사 고도 평면"}
            </p>
          )}
        </details>
      )}
    </section>
  );
}
