import { useMemo, useState } from "react";
import type { PointerEvent } from "react";
import { t } from "../../lib/i18n";
import {
  clipSeries,
  eventName,
  phases,
  rates,
  requiresAttitude,
  tiltDegrees,
} from "../../lib/replay";
import type { TelemetryResult } from "../../lib/types";
import { telemetryLabels } from "../../lib/telemetry";
import { usePlayback } from "../../workspace";
import type { Workspace } from "../../workspaceContexts";
import { TelemetryQuery } from "./Query";
import "./replay.css";

type Run = NonNullable<Workspace["result"]>;
const gauges = [
  ["altitude_agl_m", "발사점 기준", "m", 1],
  ["ground_clearance_m", "지표면까지", "m", 1],
  ["speed_m_s", "지면 속도", "m/s", 1],
  ["vz_m_s", "수직 속도", "m/s", 1],
  ["acceleration_m_s2", "가속도", "m/s²", 1],
  ["mach", "마하수", "Ma", 3],
  ["angle_of_attack_deg", "받음각", "°", 1],
  ["tilt_deg", "수직축 기울기", "°", 1],
  ["dynamic_pressure_pa", "동압", "Pa", 0],
  ["mass_kg", "질량", "kg", 3],
  ["center_of_mass_m", "무게중심", "m", 3],
  ["airspeed_m_s", "대기 속도", "m/s", 1],
] as const;

function graphName(key: string, run: Run) {
  if (key === "ground_clearance_m" && run.summary.ground_model !== "terrain")
    return `${t("기준 평면까지")} (m)`;
  const gauge = gauges.find((g) => g[0] === key);
  return gauge
    ? `${t(gauge[1])} (${gauge[2]})`
    : t(telemetryLabels[key] || key);
}

export function FlightReplay({ run }: { run: Run }) {
  const { time, setTime, frame, replay, playing, toggle, rate, setRate } =
    usePlayback();
  const s = run.summary;
  const v = frame?.values;
  if (!replay || !frame || !v) return null;
  const phase = phases[frame.phase];
  const previous = replay.events.filter((e) => e.time < time - 1e-5).at(-1);
  const next = replay.events.find((e) => e.time > time + 1e-5);
  return (
    <div className="flight-replay">
      <section className="replay-clock" aria-label={t("비행 재생")}>
        <div className="clock-head">
          <strong style={{ color: phase.color }}>
            {time >= s.end_time_s
              ? eventName({ kind: "end", time }, s.landed)
              : t(phase.label)}
          </strong>
          <span>{run.design.name}</span>
          <output>
            {time.toFixed(2)} <small>/ {s.end_time_s.toFixed(2)} s</small>
          </output>
        </div>
        <div className="clock-controls">
          <button
            type="button"
            aria-label={t("이전 이벤트")}
            disabled={!previous}
            onClick={() => previous && setTime(previous.time)}
          >
            ‹
          </button>
          <button
            type="button"
            className="primary replay-toggle"
            aria-pressed={playing}
            onClick={toggle}
          >
            {playing ? t("일시 정지") : t("재생")}
          </button>
          <button
            type="button"
            aria-label={t("다음 이벤트")}
            disabled={!next}
            onClick={() => next && setTime(next.time)}
          >
            ›
          </button>
          <input
            aria-label={t("선택 시간")}
            type="range"
            min={s.start_time_s}
            max={s.end_time_s}
            step="any"
            value={time}
            onChange={(e) => setTime(e.target.valueAsNumber)}
          />
          <select
            aria-label={t("재생 속도")}
            value={rate}
            onChange={(e) => setRate(Number(e.target.value))}
          >
            {rates.map((r) => (
              <option key={r} value={r}>
                {r}×
              </option>
            ))}
          </select>
        </div>
      </section>
      <div className="live-gauges">
        {gauges.map(([key, label, unit, digits]) => (
          <div key={key}>
            <small>
              {key === "ground_clearance_m" && s.ground_model !== "terrain"
                ? t("기준 평면까지")
                : t(label)}
            </small>
            <div>
              <strong>
                {Number.isFinite(v[key]) ? v[key].toFixed(digits) : "—"}
              </strong>{" "}
              <small>{unit}</small>
            </div>
          </div>
        ))}
      </div>
      {!run.telemetry.columns.includes("mach") && (
        <p className="caption">
          {t(
            "이전 실행에 없는 계기값은 —로 표시합니다. 동일 입력으로 재실행하면 기록됩니다.",
          )}
        </p>
      )}
      {(!replay.sixDof || replay.opens.length > 0) && (
        <p className="caption">
          {!replay.sixDof
            ? t("3자유도는 기체 자세와 받음각을 계산하지 않습니다.")
            : t(
                "낙하산 전개 후 자세는 마지막 계산값입니다. 낙하산 모양은 전개 상태를 나타냅니다.",
              )}
        </p>
      )}
      <section className="event-list" aria-label={t("비행 이벤트")}>
        {replay.events.map((e) => (
          <button
            type="button"
            key={e.kind + e.name + e.time}
            aria-pressed={Math.abs(e.time - time) < 0.001}
            onClick={() => setTime(e.time)}
          >
            <span>{eventName(e, s.landed)}</span> <b>{e.time.toFixed(2)} s</b>
          </button>
        ))}
      </section>
      <FlightGraph run={run} />
      <details className="replay-values">
        <summary>{t("선택 시간의 수치 / 키보드 접근")}</summary>
        <table>
          <tbody>
            {Object.entries(v).map(([key, value]) => (
              <tr key={key}>
                <th>{graphName(key, run)}</th>
                <td>{value.toPrecision(7)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

function FlightGraph({ run }: { run: Run }) {
  const { time, setTime, frame, replay } = usePlayback();
  const [query, setQuery] = useState<TelemetryResult | null>(null);
  const [queryKey, resetQuery] = useState(0);
  const [chosen, choose] = useState("altitude_agl_m");
  const [windowRange, setWindow] = useState<[number, number] | null>(null);
  const [reference, setReference] = useState<number | null>(null);
  const data = query ?? run.telemetry;
  const cols = data.columns;
  const keys = cols.filter(
    (c) => c !== "time_s" && (replay?.sixDof || !requiresAttitude(c)),
  );
  if (cols.includes("z_asl_m")) keys.unshift("altitude_agl_m");
  if (["vx_m_s", "vy_m_s", "vz_m_s"].every((c) => cols.includes(c)))
    keys.push("speed_m_s");
  if (replay?.sixDof && cols.includes("e1") && cols.includes("e2"))
    keys.push("tilt_deg");
  const key = keys.includes(chosen) ? chosen : keys[0];
  const first = data.data[0]?.[0] ?? run.summary.start_time_s;
  const last = data.data.at(-1)?.[0] ?? run.summary.end_time_s;
  const [start, end] = windowRange ?? [first, last];
  const span = Math.max(1e-9, end - start);
  const visible = time >= start && time <= end;
  const zoom = (factor: number) => {
    const len = Math.min(last - first, Math.max(0.05, span * factor));
    const left = Math.max(
      first,
      Math.min(last - len, (visible ? time : (start + end) / 2) - len / 2),
    );
    setWindow([left, left + len]);
  };
  const plot = useMemo(() => {
    const column = cols.indexOf(key);
    const [vx, vy, vz] = ["vx_m_s", "vy_m_s", "vz_m_s"].map((c) =>
      cols.indexOf(c),
    );
    const altitude = cols.indexOf("z_asl_m");
    const canopy = replay?.opens[0]?.time ?? Infinity;
    const e1 = cols.indexOf("e1"),
      e2 = cols.indexOf("e2");
    const series = data.data
      .filter(
        (row) =>
          key !== "angle_of_attack_deg" ||
          (row[0] < canopy && row[cols.indexOf("airspeed_m_s")] > 1e-6),
      )
      .map((row) => {
        let y = row[column];
        if (key === "altitude_agl_m")
          y = row[altitude] - run.design.environment.elevation;
        if (key === "speed_m_s") y = Math.hypot(row[vx], row[vy], row[vz]);
        if (key === "tilt_deg") y = tiltDegrees(row[e1], row[e2]);
        return { time: row[0], y };
      });
    const points = clipSeries(series, start, end);
    const ys = points.map((p) => p.y);
    const min = ys.length ? Math.min(...ys) : 0;
    const max = ys.length ? Math.max(...ys) : 1;
    const x = (at: number) =>
      start === end ? 393 : 96 + ((at - start) / span) * 594;
    const y = (value: number) =>
      max === min ? 135 : 232 - ((value - min) / (max - min)) * 194;
    return {
      x,
      y,
      min,
      max,
      points: points.map((p) => `${x(p.time)},${y(p.y)}`).join(" "),
      count: points.length,
      single: points.length === 1 ? points[0] : null,
    };
  }, [cols, data, key, start, end, span, run, replay]);
  const scrub = (e: PointerEvent<SVGSVGElement>) => {
    const matrix = e.currentTarget.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(
      matrix.inverse(),
    );
    if (plot.count)
      setTime(
        start + (end - start) * Math.min(1, Math.max(0, (point.x - 96) / 594)),
      );
  };
  const current = frame?.values[key];
  const base =
    reference == null ? null : replay?.sample(reference)?.values[key];
  const gauge = gauges.find((g) => g[0] === key);
  const digits = gauge?.[3] ?? 3;
  const unit = gauge?.[2] ?? graphName(key, run).match(/\((.+)\)$/)?.[1];
  const show = (x: number) =>
    Math.abs(x) < 1e-6 ? "0" : Number(x.toPrecision(5)).toString();
  return (
    <section className="replay-graph">
      <div className="graph-tools">
        <select
          aria-label={t("그래프 변수")}
          value={key}
          onChange={(e) => choose(e.target.value)}
        >
          {keys.map((k) => (
            <option key={k} value={k}>
              {graphName(k, run)}
            </option>
          ))}
        </select>
        <button
          type="button"
          aria-label={t("그래프 확대")}
          onClick={() => zoom(0.5)}
          disabled={span <= 0.05}
        >
          ＋
        </button>
        <button
          type="button"
          aria-label={t("그래프 축소")}
          onClick={() => zoom(2)}
          disabled={!windowRange}
        >
          −
        </button>
        <button
          type="button"
          onClick={() => {
            setWindow(null);
            setQuery(null);
            resetQuery((n) => n + 1);
            setReference(null);
          }}
        >
          {t("전 구간")}
        </button>
      </div>
      {!plot.count && (
        <p role="status">
          {t("선택한 구간에 자료가 없습니다. 조회 범위를 변경하세요.")}
        </p>
      )}
      <svg
        className="chart"
        viewBox="0 0 760 278"
        role="img"
        aria-label={t("{0} 시계열", graphName(key, run))}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          scrub(e);
        }}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId)) scrub(e);
        }}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line
              x1="96"
              x2="690"
              y1={38 + i * 48.5}
              y2={38 + i * 48.5}
              stroke="#dfe5e9"
            />
            <text x="89" y={44 + i * 48.5} textAnchor="end">
              {plot.max !== plot.min || i === 2
                ? show(plot.max - ((plot.max - plot.min) * i) / 4)
                : ""}
            </text>
            {(start !== end || i === 2) && (
              <text
                x={plot.x(start + (span * i) / 4)}
                y="264"
                textAnchor="middle"
              >
                {Number((start + (span * i) / 4).toFixed(span < 1 ? 3 : 2))} s
              </text>
            )}
          </g>
        ))}
        {replay?.sections.map((section) => {
          const from = Math.max(start, section.start),
            to = Math.min(end, section.end);
          return to <= from ? null : (
            <rect
              key={section.start}
              x={plot.x(from)}
              y="14"
              width={plot.x(to) - plot.x(from)}
              height="6"
              fill={phases[section.phase].color}
            />
          );
        })}
        <polyline
          points={plot.points}
          fill="none"
          stroke="#203d54"
          strokeWidth="2.8"
          strokeLinejoin="round"
        />
        {plot.single && (
          <circle
            cx={plot.x(plot.single.time)}
            cy={plot.y(plot.single.y)}
            r="4"
            fill="#203d54"
          />
        )}
        {reference != null && reference >= start && reference <= end && (
          <line
            x1={plot.x(reference)}
            x2={plot.x(reference)}
            y1="26"
            y2="237"
            stroke="#9e672b"
            strokeWidth="2"
            strokeDasharray="6 4"
          />
        )}
        {visible && plot.count > 0 && (
          <g>
            <line
              x1={plot.x(time)}
              x2={plot.x(time)}
              y1="26"
              y2="237"
              stroke="#007972"
              strokeWidth="2"
            />
            {current != null &&
              current >= plot.min - 1e-6 &&
              current <= plot.max + 1e-6 && (
                <circle
                  cx={plot.x(time)}
                  cy={plot.y(current)}
                  r="6"
                  fill="#007972"
                  stroke="white"
                  strokeWidth="2"
                />
              )}
          </g>
        )}
      </svg>
      <div className="graph-tools">
        <b>
          {current?.toFixed(digits) ?? "—"} {unit}
        </b>
        <button
          type="button"
          onClick={() => setReference(reference == null ? time : null)}
        >
          {reference == null ? t("비교점 지정") : t("비교점 해제")}
        </button>
        {reference != null && (
          <span>
            {reference.toFixed(2)} s → {time.toFixed(2)} s · Δt{" "}
            {(time - reference).toFixed(2)} s · Δ{" "}
            {base != null && current != null
              ? (current - base).toFixed(digits)
              : "—"}{" "}
            {unit}
          </span>
        )}
        {!visible && (
          <button type="button" onClick={() => setTime(start)}>
            {t("표시 구간으로 이동")}
          </button>
        )}
      </div>
      <TelemetryQuery
        key={queryKey}
        onResult={(id, value) => {
          if (id !== run.runId) return;
          setQuery(value);
          if (!value) resetQuery((n) => n + 1);
          setWindow(null);
          setReference(null);
        }}
      />
    </section>
  );
}
