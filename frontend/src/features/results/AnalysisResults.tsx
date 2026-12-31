import { t, useLanguage } from "../../lib/i18n";
import { memo, useState } from "react";
import { landingPlot, sensorOptions, stageTrials } from "../../lib/analysis";
import { desktopApi } from "../../lib/bridge";
import type { FlightSummary, MonteCarloReport } from "../../lib/types";
import { useWorkspaceActions } from "../../workspace";
import { unopenedTrials } from "../../lib/ignition";
import { IgnitionMargin } from "../rocket/IgnitionCircuit";
import { FlightFitResults } from "./FlightFit";
import { RecoveryResults } from "./RecoveryResults";

const metrics = [
  ["apogee_agl_m", "최고점 AGL"],
  ["impact_x_m", "착륙 동쪽"],
  ["impact_y_m", "착륙 북쪽"],
  ["impact_distance_m", "발사점부터 거리"],
] as const;

function Dispersion({
  report,
  observed,
}: {
  report: MonteCarloReport;
  observed?: [number, number] | null;
}) {
  const stages = report.stages ?? [];
  // The uppermost stage is the one the summary and the flight record describe.
  const [order, setOrder] = useState(stages.length);
  const stage = stages.find((item) => item.order === order);
  const shown = stage ?? report;
  const plot = landingPlot(
    stage ? stageTrials(report.trials, stage) : report.trials,
    shown.landing_region,
    order === stages.length ? observed : null,
  );
  const failed = stages.flatMap(({ name, order: position }) => {
    const count = report.trials.filter((trial) =>
      trial.failed_separations?.includes(position),
    ).length;
    return count ? [{ name, count }] : [];
  });
  const unopened = unopenedTrials(report.trials);
  return (
    <>
      {stages.length > 0 && (
        <>
          <table>
            <caption>{t("단별 착륙 분포 (m)")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("단")}</th>
                <th scope="col">{t("착륙 표본")}</th>
                <th scope="col">{t("중심 동쪽 · 북쪽")}</th>
                <th scope="col">{t("반경 50% · 90% · 95%")}</th>
              </tr>
            </thead>
            <tbody>
              {stages.map((item) => {
                const region = item.landing_region;
                return (
                  <tr key={item.stage_id}>
                    <th scope="row">{item.name}</th>
                    <td>{item.impact_x_m?.count ?? 0}</td>
                    <td>
                      {region
                        ? region.center_m.map((v) => v.toFixed(1)).join(" · ")
                        : "—"}
                    </td>
                    <td>
                      {region
                        ? [
                            region.radius50_m,
                            region.radius90_m,
                            region.radius95_m,
                          ]
                            .map((v) => v.toFixed(1))
                            .join(" · ")
                        : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {failed.map(({ name, count }) => (
            <p className="notice" key={name}>
              {t(
                "{0}회 중 {1}회는 {2}이(가) 분리되지 않아 위쪽 단과 함께 떨어졌습니다.",
                report.trials.length,
                count,
                name,
              )}
            </p>
          ))}
          <label className="field">
            {t("그림과 통계에 표시할 단")}
            <select
              value={order}
              onChange={(event) => setOrder(Number(event.target.value))}
            >
              {stages.map((item) => (
                <option key={item.stage_id} value={item.order}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      <div className="dispersion">
        <div className="distribution-table">
          <table>
            <caption>{t("관측된 비행 사건별 분포 (m)")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("항목")}</th>
                <th scope="col">{t("표본 수")}</th>
                <th scope="col">{t("평균")}</th>
                <th scope="col">{t("표준편차")}</th>
                <th scope="col">5%</th>
                <th scope="col">{t("중앙값")}</th>
                <th scope="col">95%</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map(([key, name]) => {
                const stats = key === "apogee_agl_m" ? report[key] : shown[key];
                return (
                  <tr key={key}>
                    <th scope="row">{t(name)}</th>
                    <td>{stats?.count ?? 0}</td>
                    {stats ? (
                      <>
                        <td>{stats.mean.toFixed(2)}</td>
                        <td>{stats.std.toFixed(2)}</td>
                        <td>{stats.p05.toFixed(2)}</td>
                        <td>{stats.p50.toFixed(2)}</td>
                        <td>{stats.p95.toFixed(2)}</td>
                      </>
                    ) : (
                      <td colSpan={5}>{t("관측값 없음")}</td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {plot && (
          <svg
            className="landing-plot"
            viewBox="0 0 320 208"
            role="img"
            aria-label={t(
              "발사점 기준 착륙 위치 {0}개, 동쪽과 북쪽 좌표(m)",
              plot.points.length,
            )}
          >
            <rect
              x="65"
              y="15"
              width="220"
              height="150"
              fill="none"
              stroke="var(--border)"
            />
            <text x="60" y="20" textAnchor="end">
              {plot.north.toFixed(2)}
            </text>
            <text x="60" y="165" textAnchor="end">
              {plot.south.toFixed(2)}
            </text>
            <text x="60" y="94" textAnchor="end">
              {t("북쪽 (m)")}
            </text>
            <text x="65" y="180" textAnchor="middle">
              {plot.west.toFixed(2)}
            </text>
            <text x="285" y="180" textAnchor="middle">
              {plot.east.toFixed(2)}
            </text>
            <text x="175" y="198" textAnchor="middle">
              {t("동쪽 (m)")}
            </text>
            {plot.rings.map(({ px, py, radius, percent }) => (
              <circle
                key={percent}
                cx={px}
                cy={py}
                r={radius}
                style={{
                  fill: "none",
                  stroke: "currentColor",
                  strokeWidth: 1,
                  strokeDasharray:
                    percent === 95 ? "2 3" : percent === 90 ? "7 3" : undefined,
                  opacity: 0.7,
                }}
              />
            ))}
            {plot.points.map(({ trial, x, y, px, py, unopened }) => (
              <circle
                key={trial}
                cx={px}
                cy={py}
                r="3"
                opacity="0.7"
                style={
                  unopened
                    ? { fill: "none", stroke: "currentColor" }
                    : undefined
                }
              >
                <title>
                  {t(
                    "{0}회 · 동쪽 {1} m · 북쪽 {2} m",
                    trial,
                    x.toFixed(2),
                    y.toFixed(2),
                  )}
                </title>
              </circle>
            ))}
            {plot.observed && (
              <path
                d={`M${plot.observed.px - 5} ${plot.observed.py - 5}l10 10m0 -10l-10 10`}
                stroke="currentColor"
                strokeWidth="2.5"
              >
                <title>{t("기록상 착륙점")}</title>
              </path>
            )}
          </svg>
        )}
      </div>
      {unopened > 0 && (
        <p className="notice">
          {t(
            "{0}회 중 {1}회는 점화 전류가 부족해 낙하산이 펴지지 않았습니다. 이 비행의 착지점도 분포에 들어 있으며 그림에서 빈 원으로 표시합니다.",
            report.trials.length,
            unopened,
          )}
        </p>
      )}
      {!!plot?.rings.length && (
        <>
          <p>
            {t("착륙 표본의 좌표별 중앙값 기준 반경")} ·{" "}
            {plot.rings
              .map(
                (r) =>
                  `${r.percent}% ${r.metres.toFixed(1)} m${r.inside == null ? "" : r.inside ? t(" (포함)") : t(" (미포함)")}`,
              )
              .join(" · ")}
          </p>
          <p className="caption">
            {t(
              "원은 계산 표본의 분포입니다. ×는 정지가 관측된 경우의 추정 착륙점입니다. 실제 포함 확률은 별도 비행으로 검증해야 합니다.",
            )}
          </p>
        </>
      )}
      <p className="caption">
        {t(
          "기준 비행은 통계에서 제외합니다. 5%와 95%는 각 항목의 백분위수입니다. 최고점 또는 착륙에 도달하지 않은 비행은 해당 항목에서 제외합니다.",
        )}
      </p>
    </>
  );
}

export const AnalysisResults = memo(function AnalysisResults({
  runId,
  summary,
}: {
  runId: string;
  summary: FlightSummary;
}) {
  useLanguage(); // memo() would otherwise keep the previous language.
  const { act } = useWorkspaceActions();
  const {
    monte_carlo: report,
    sensor_samples: devices,
    flight_fit: fit,
  } = summary;
  function exportData(source: "monte_carlo" | "sensors") {
    void act(async () => {
      await (await desktopApi()).export_csv(runId, source);
    });
  }
  return (
    <>
      {fit && <FlightFitResults fit={fit} />}
      {summary.recovery && (
        <RecoveryResults
          report={summary.recovery}
          recordDigest={fit?.calibration.sha256}
        />
      )}
      {report && (
        <section>
          <div className="panel-toolbar">
            <h2>{t("몬테카를로 · {0}회", report.trials.length)}</h2>
            <span>{t("시드 {0}", report.settings.seed ?? 0)}</span>
            <button type="button" onClick={() => exportData("monte_carlo")}>
              {t("표본별 CSV 내보내기")}
            </button>
          </div>
          <Dispersion
            report={report}
            observed={
              summary.recovery?.status === "touchdown_inferred"
                ? summary.recovery.target_xy_m
                : null
            }
          />
        </section>
      )}
      {summary.ignition && (
        <section className="ignition-result">
          <h2>{t("낙하산 점화 회로")}</h2>
          <IgnitionMargin report={summary.ignition} />
        </section>
      )}
      {devices && devices.length > 0 && (
        <div className="panel-toolbar">
          <h2>{t("기준 비행 센서")}</h2>
          {devices.map(({ kind, sampling_rate_hz, rows }) => (
            <span key={kind}>
              {t(
                "{0} · {1} Hz · {2}개",
                t(
                  sensorOptions.find((item) => item.kind === kind)?.label ??
                    kind,
                ),
                sampling_rate_hz,
                rows,
              )}
            </span>
          ))}
          <button type="button" onClick={() => exportData("sensors")}>
            {t("센서 CSV 내보내기")}
          </button>
        </div>
      )}
    </>
  );
});
