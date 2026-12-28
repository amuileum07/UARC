import { t, translateMessage } from "../../lib/i18n";
import type { FlightFit } from "../../lib/types";
import { useWorkspace } from "../../workspace";

const LINES = [
  { name: "비행 기록", width: 3, dash: undefined, color: "#333333" },
  { name: "이번 설정", width: 2, dash: "3 5", color: "#777777" },
  { name: "보정 후", width: 2, dash: "10 5", color: "#333333" },
] as const;

function ClimbChart({ climb }: { climb: FlightFit["climb"] }) {
  const end = climb.at(-1)?.[0] || 1;
  const top = Math.max(...climb.flatMap((row) => row.slice(1)), 1);
  return (
    <svg
      className="chart"
      viewBox="0 0 760 300"
      role="img"
      aria-label={t("비행 기록과 보정 전후의 상승 고도")}
    >
      <line x1="45" y1="260" x2="725" y2="260" stroke="#bcbcbc" />
      <line x1="45" y1="40" x2="45" y2="260" stroke="#bcbcbc" />
      {LINES.map((line, i) => (
        <g key={line.name}>
          <polyline
            points={climb
              .map(
                (row) =>
                  `${45 + (row[0] / end) * 680},${260 - (Math.max(row[i + 1], 0) / top) * 220}`,
              )
              .join(" ")}
            fill="none"
            stroke={line.color}
            strokeWidth={line.width}
            strokeDasharray={line.dash}
          />
          <line
            x1={480}
            x2={520}
            y1={190 + i * 20}
            y2={190 + i * 20}
            stroke={line.color}
            strokeWidth={line.width}
            strokeDasharray={line.dash}
          />
          <text x={528} y={194 + i * 20}>
            {t(line.name)}
          </text>
        </g>
      ))}
      <text x="5" y="45">
        {top.toFixed(0)} m
      </text>
      <text x="5" y="260">
        0 m
      </text>
      <text x="690" y="285">
        {end.toFixed(1)} s
      </text>
    </svg>
  );
}

export function FlightFitResults({ fit }: { fit: FlightFit }) {
  const { design, edit } = useWorkspace();
  const { calibration } = fit;
  const current = design.calibration;
  const applied =
    current?.sha256 === calibration.sha256 &&
    current.drag_factor === calibration.drag_factor &&
    current.thrust_factor === calibration.thrust_factor;
  const share = (value: number) =>
    `${value >= fit.measured_apogee_m ? "+" : "−"}${Math.abs((value / fit.measured_apogee_m - 1) * 100).toFixed(1)}%`;
  const rows = [
    [fit.measured_apogee_m, fit.measured_apogee_time_s],
    [fit.before_apogee_m, fit.before_apogee_time_s],
    [fit.after_apogee_m, fit.after_apogee_time_s],
  ];
  return (
    <section>
      <div className="panel-toolbar">
        <h2>{t("비행 기록과 비교")}</h2>
        <span title={calibration.sha256}>{calibration.filename}</span>
        <button
          type="button"
          disabled={applied}
          onClick={() => edit(["calibration"], calibration)}
        >
          {applied ? t("설계에 적용됨") : t("이 배율을 설계에 적용")}
        </button>
      </div>
      {fit.notes.map((note) => (
        <p className="notice warning" key={note}>
          {translateMessage(note)}
        </p>
      ))}
      <div className="distribution-table">
        <table>
          <thead>
            <tr>
              <th scope="col">{t("항목")}</th>
              <th scope="col">{t("고도계 최고 고도")}</th>
              <th scope="col">{t("기록과의 차이")}</th>
              <th scope="col">{t("상승 시간")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([height, time], i) => (
              <tr key={LINES[i].name}>
                <th scope="row">{t(LINES[i].name)}</th>
                <td>{height.toFixed(1)} m</td>
                <td>{i ? share(height) : "—"}</td>
                <td>{time.toFixed(1)} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        {t(
          "항력 × {0} (±{1}%) · 추력 × {2} (±{3}%)",
          calibration.drag_factor.toFixed(3),
          calibration.drag_std_pct.toFixed(0),
          calibration.thrust_factor.toFixed(3),
          calibration.thrust_std_pct.toFixed(1),
        )}
      </p>
      <ClimbChart climb={fit.climb} />
      <p className="caption">
        {t(
          "두 배율은 보정 없는 계산에 곱하는 값입니다. 연소가 끝난 뒤의 상승 구간으로 구합니다. 추력 배율에는 질량과 발사각의 오차도 섞입니다. 상승 시간은 최고 고도의 1%를 지날 때부터 잽니다. 한 번의 비행으로는 모터마다 다른 추력을 알 수 없으므로 몬테카를로 표준편차는 줄이지 마세요.",
        )}
      </p>
    </section>
  );
}
