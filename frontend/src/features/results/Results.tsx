import { currentLanguage, t, translateMessage } from "../../lib/i18n";
import { useState } from "react";
import { desktopApi } from "../../lib/bridge";
import {
  useWorkspace,
  useWorkspaceActions,
  useSimulation,
} from "../../workspace";
import { runStateLabels } from "../../lib/telemetry";
import { FlightReplay } from "./FlightReplay";
import { AnalysisResults } from "./AnalysisResults";
import { StageResults } from "./StageResults";

const measure = (value: number | null | undefined, unit: string) =>
  value == null ? "—" : `${value.toFixed(1)} ${unit}`;

function InputStatus() {
  const { problems, runStatus } = useWorkspace();
  const messages = new Set(Object.values(problems));
  // Terrain and launch-height issues block a run without being field problems.
  if (runStatus.state === "blocked" && !Object.keys(problems).length)
    messages.add(runStatus.message);
  return (
    <div aria-live="polite">
      {[...messages].map((message) => (
        <p className="notice warning" key={message}>
          {message}
        </p>
      ))}
      {messages.size === 0 && (
        <p className="muted">{t("보고된 입력 오류 없음")}</p>
      )}
    </div>
  );
}

export function Jobs() {
  const w = { ...useWorkspaceActions(), ...useSimulation() };
  return (
    <div className="panel scroll">
      <table>
        <caption className="sr-only">{t("시뮬레이션 실행 이력")}</caption>
        <thead>
          <tr>
            <th>{t("실행")}</th>
            <th>{t("상태")}</th>
            <th>{t("단계")}</th>
            <th>{t("최대 RSS")}</th>
            <th>{t("작업")}</th>
          </tr>
        </thead>
        <tbody>
          {w.runs.map((run) => (
            <tr
              key={run.run_id}
              className={w.selectedRun === run.run_id ? "active-row" : ""}
            >
              <td>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => w.selectRun(run.run_id)}
                >
                  {run.run_id.slice(0, 8)}
                </button>
              </td>
              <td>{t(runStateLabels[run.state])}</td>
              <td>{translateMessage(run.stage)}</td>
              <td>{(run.peak_rss_bytes / 1048576).toFixed(0)} MiB</td>
              <td>
                {["queued", "running", "cancelling"].includes(run.state) ? (
                  <button
                    type="button"
                    disabled={run.state === "cancelling"}
                    onClick={() =>
                      void w.act(async () => {
                        await (await desktopApi()).cancel_run(run.run_id);
                      })
                    }
                  >
                    {t("취소")}
                  </button>
                ) : (
                  <span className="muted">
                    {new Date(run.created_at).toLocaleString(currentLanguage())}
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!w.runs.length && (
        <p className="empty">
          {t("실행하면 이곳에 상태와 이력이 표시됩니다.")}
        </p>
      )}
      {w.runs.find((run) => run.run_id === w.selectedRun)?.error && (
        <p className="notice warning">
          {translateMessage(
            w.runs.find((run) => run.run_id === w.selectedRun)?.error ?? "",
          )}
        </p>
      )}
      <h3>{t("입력·연결 상태")}</h3>
      <InputStatus />
    </div>
  );
}
export function Results() {
  const w = { ...useWorkspaceActions(), ...useSimulation() };
  const [rerunning, setRerunning] = useState(false);
  const failure = w.runs.find((run) => run.run_id === w.selectedRun)?.error;
  if (!w.result)
    return (
      <div className="empty">
        <h2>{t("비행 결과")}</h2>
        <p role="status">
          {w.selectedRun
            ? t(
                "실행 {0} · {1}{2}",
                w.selectedRun.slice(0, 8),
                t(runStateLabels[w.selectedRunState ?? ""] || "상태 확인 중"),
                w.selectedRunState === "succeeded"
                  ? t(" · 결과 불러오는 중…")
                  : "",
              )
            : t("하단 실행 이력에서 완료된 실행을 선택하세요.")}
        </p>
        {failure && (
          <p className="notice warning" role="alert">
            {translateMessage(failure)}
          </p>
        )}
        <p className="muted">{t("결과는 당시 입력 스냅샷을 사용합니다.")}</p>
      </div>
    );
  const { summary } = w.result;
  const extendedBelow = Math.max(
    summary.weather_extended_below_m ?? 0,
    ...(summary.monte_carlo?.trials ?? []).map(
      (trial) => trial.weather_extended_below_m ?? 0,
    ),
  );
  const east = summary.impact_x_m,
    north = summary.impact_y_m;
  const distance =
    east == null || north == null ? null : Math.hypot(east, north);
  const bearing =
    east == null || north == null || !distance
      ? null
      : ((Math.atan2(east, north) * 180) / Math.PI + 360) % 360;
  return (
    <div className="panel scroll">
      <div className="panel-toolbar">
        <h2>{t("비행 결과 · {0}", w.selectedRun.slice(0, 8))}</h2>
        <button
          type="button"
          onClick={() =>
            void w.act(async () => {
              await (await desktopApi()).export_csv(w.selectedRun);
            })
          }
        >
          {t("CSV 내보내기")}
        </button>
        <button
          type="button"
          disabled={rerunning}
          onClick={() =>
            void w.act(async () => {
              if (rerunning) return;
              setRerunning(true);
              try {
                const run = await (await desktopApi()).rerun(w.selectedRun);
                w.selectRun(run.run_id);
              } finally {
                setRerunning(false);
              }
            })
          }
        >
          {rerunning ? t("재실행 요청 중…") : t("동일 입력 재실행")}
        </button>
        <button
          type="button"
          onClick={() =>
            void w.act(async () =>
              w.replace(await (await desktopApi()).get_design(w.selectedRun)),
            )
          }
        >
          {t("이 설계 불러오기")}
        </button>
      </div>
      <div className="metrics">
        <span>
          {t("최고 고도")}{" "}
          <strong>{summary.max_altitude_agl_m.toFixed(1)} m</strong>
        </span>
        <span>
          {t("고도계 표시 최고 고도")}{" "}
          <strong>{measure(summary.apogee_barometric_agl_m, "m")}</strong>
        </span>
        <span>
          {t("최대 속도")}{" "}
          <strong>{summary.max_speed_m_s.toFixed(1)} m/s</strong>
        </span>
        <span>
          {t("레일 이탈 속도")}{" "}
          <strong>{measure(summary.rail_exit_speed_m_s, "m/s")}</strong>
        </span>
        <span>
          {t("최대 가속도 · 상승 중")}{" "}
          <strong>{measure(summary.max_acceleration_m_s2, "m/s²")}</strong>
        </span>
        <span>
          {t("비행 시간")} <strong>{summary.duration_s.toFixed(2)} s</strong>
        </span>
        <span>
          Max Q <strong>{measure(summary.max_q_pa, "Pa")}</strong>
        </span>
      </div>
      <p className="muted">
        {summary.max_acceleration_m_s2 === undefined
          ? t(
              "이 실행은 레일 이탈 속도와 최대 가속도를 저장하기 전 버전의 결과입니다. 동일 입력으로 재실행하면 표시됩니다.",
            )
          : t(
              "레일 이탈 속도는 위쪽 레일 버튼이 레일을 벗어날 때의 지면 기준 속도입니다. 최대 가속도는 기체가 실제로 움직이는 가속도여서 가속도계 값과 중력만큼 다르며, 낙하산이 펴질 때의 충격은 포함하지 않습니다.",
            )}
      </p>
      {summary.apogee_barometric_agl_m != null && (
        <p className="muted">
          {t(
            "고도계 표시 최고 고도는 발사대에서 0으로 맞춘 기압고도계가 읽을 값입니다. 기압고도계는 표준대기를 가정하므로 더운 날에는 실제보다 낮게, 추운 날에는 높게 읽습니다. 비행 기록과 비교할 때는 이 값을 쓰세요.",
          )}
        </p>
      )}
      <StageResults runId={w.result.runId} summary={summary} />
      <AnalysisResults runId={w.result.runId} summary={summary} />
      <FlightReplay key={w.result.runId} run={w.result} />
      <p className="notice">
        {summary.landed
          ? t(
              "예측 착륙 · {0} · {1}°, {2}°",
              summary.ground_model === "terrain"
                ? t("지형 충돌")
                : t("발사 고도 평면"),
              summary.impact_latitude?.toFixed(6),
              summary.impact_longitude?.toFixed(6),
            )
          : t("착륙 위치 없음 · 종료 사유: {0}", summary.termination_reason)}
        {summary.landed && distance != null && (
          <span>
            {" "}
            · {t("발사점에서 거리·방향")} {distance.toFixed(1)} m
            {bearing != null && ` · ${bearing.toFixed(1)}°`} · {t("착륙 속도")}{" "}
            {measure(summary.impact_speed_m_s, "m/s")}
          </span>
        )}
      </p>
      {extendedBelow >= 1 && (
        <p className="notice">
          {t(
            "기상 자료보다 최대 {0} m 낮은 곳까지 내려갔습니다. 그 구간의 기온과 바람은 자료의 가장 낮은 고도 값을 그대로 썼으므로 착륙 위치 오차가 더 클 수 있습니다.",
            extendedBelow.toFixed(1),
          )}
        </p>
      )}
      <p className="caption">
        {t(
          "AGL은 발사 고도 기준. 위치는 예측값이며 바람·모델·지형 해상도 오차가 포함됩니다.",
        )}
      </p>
    </div>
  );
}
