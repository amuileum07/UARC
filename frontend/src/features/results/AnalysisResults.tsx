import { memo } from "react";
import { landingPlot, sensorOptions } from "../../lib/analysis";
import { desktopApi } from "../../lib/bridge";
import type { FlightSummary, MonteCarloReport } from "../../lib/types";
import { useWorkspaceActions } from "../../workspace";

const metrics = [
  ["apogee_agl_m", "최고점 AGL"],
  ["impact_x_m", "착륙 동쪽"],
  ["impact_y_m", "착륙 북쪽"],
  ["impact_distance_m", "발사점부터 거리"],
] as const;

function Dispersion({ report }: { report: MonteCarloReport }) {
  const plot = landingPlot(report.trials);
  return (
    <>
      <div className="dispersion">
        <div className="distribution-table">
          <table>
            <caption>관측된 비행 사건별 분포 (m)</caption>
            <thead>
              <tr>
                <th scope="col">항목</th>
                <th scope="col">표본 수</th>
                <th scope="col">평균</th>
                <th scope="col">표준편차</th>
                <th scope="col">5%</th>
                <th scope="col">중앙값</th>
                <th scope="col">95%</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map(([key, name]) => {
                const stats = report[key];
                return (
                  <tr key={key}>
                    <th scope="row">{name}</th>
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
                      <td colSpan={5}>관측값 없음</td>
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
            aria-label={`발사점 기준 착륙 위치 ${plot.points.length}개, 동쪽과 북쪽 좌표(m)`}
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
              북쪽 (m)
            </text>
            <text x="65" y="180" textAnchor="middle">
              {plot.west.toFixed(2)}
            </text>
            <text x="285" y="180" textAnchor="middle">
              {plot.east.toFixed(2)}
            </text>
            <text x="175" y="198" textAnchor="middle">
              동쪽 (m)
            </text>
            {plot.points.map(({ trial, x, y, px, py }) => (
              <circle key={trial} cx={px} cy={py} r="3" opacity="0.7">
                <title>{`${trial}회 · 동쪽 ${x.toFixed(2)} m · 북쪽 ${y.toFixed(2)} m`}</title>
              </circle>
            ))}
          </svg>
        )}
      </div>
      <p className="caption">
        기준 비행은 통계에서 제외합니다. 5%와 95%는 각 항목의 백분위수입니다.
        최고점 또는 착륙에 도달하지 않은 비행은 해당 항목에서 제외합니다.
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
  const { act } = useWorkspaceActions();
  const { monte_carlo: report, sensor_samples: devices } = summary;
  function exportData(source: "monte_carlo" | "sensors") {
    void act(async () => {
      await (await desktopApi()).export_csv(runId, source);
    });
  }
  return (
    <>
      {report && (
        <section>
          <div className="panel-toolbar">
            <h2>몬테카를로 · {report.trials.length}회</h2>
            <span>시드 {report.settings.seed ?? 0}</span>
            <button type="button" onClick={() => exportData("monte_carlo")}>
              표본별 CSV 내보내기
            </button>
          </div>
          <Dispersion report={report} />
        </section>
      )}
      {devices && devices.length > 0 && (
        <div className="panel-toolbar">
          <h2>기준 비행 센서</h2>
          {devices.map(({ kind, sampling_rate_hz, rows }) => (
            <span key={kind}>
              {sensorOptions.find((item) => item.kind === kind)?.label ?? kind}{" "}
              · {sampling_rate_hz} Hz · {rows}개
            </span>
          ))}
          <button type="button" onClick={() => exportData("sensors")}>
            센서 CSV 내보내기
          </button>
        </div>
      )}
    </>
  );
});
