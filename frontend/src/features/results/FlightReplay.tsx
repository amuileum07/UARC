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
import { sampleMultistageAt } from "../../lib/staging";
import type { TelemetryResult } from "../../lib/types";
import { telemetryLabels } from "../../lib/telemetry";
import { usePlayback } from "../../workspace";
import type { Workspace } from "../../workspaceContexts";
import { TelemetryQuery } from "./Query";

type Run = NonNullable<Workspace["result"]>;
const gauges = [
  ["altitude_agl_m", "발사점 기준 고도", "m", 1],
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

function extraChannelMeta(
  key: string,
  run: Run,
): { label: string; unit: string; digits: number } | null {
  const multi = run.multistage;
  if (!multi) return null;
  if (key.startsWith("tether:")) {
    const [, idxText, field] = key.split(":");
    const track = (multi.tethers ?? [])[Number(idxText)];
    if (!track) return null;
    if (field === "tension_n")
      return { label: `${t("줄 장력")} · ${track.name}`, unit: "N", digits: 1 };
    if (field === "distance_m")
      return {
        label: `${t("줄 끝단 거리")} · ${track.name}`,
        unit: "m",
        digits: 2,
      };
    if (field === "elongation_m")
      return {
        label: `${t("줄 신장량")} · ${track.name}`,
        unit: "m",
        digits: 3,
      };
    if (field === "extension_rate_m_s")
      return {
        label: `${t("줄 신장 속도")} · ${track.name}`,
        unit: "m/s",
        digits: 2,
      };
  }
  if (key.startsWith("stage:")) {
    const [, idxText, field] = key.split(":");
    const track = (multi.stages ?? [])[Number(idxText)];
    if (!track) return null;
    if (field === "altitude_agl_m")
      return {
        label: `${track.name} · ${t("발사점 기준 고도")}`,
        unit: "m",
        digits: 1,
      };
    if (field === "speed_m_s")
      return {
        label: `${track.name} · ${t("지면 속도")}`,
        unit: "m/s",
        digits: 1,
      };
  }
  return null;
}

function graphName(key: string, run: Run) {
  const extra = extraChannelMeta(key, run);
  if (extra) return `${extra.label} (${extra.unit})`;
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
  const liveMulti = sampleMultistageAt(run.multistage, time);
  const previous = replay.events.filter((e) => e.time < time - 1e-5).at(-1);
  const next = replay.events.find((e) => e.time > time + 1e-5);
  return (
    <>
      <FlightGraph run={run} />
      <section className="panel-toolbar" aria-label={t("비행 재생")}>
        <button type="button" aria-pressed={playing} onClick={toggle}>
          {playing ? t("일시 정지") : t("재생")}
        </button>
        <label>
          {t("재생 속도")}{" "}
          <select
            value={rate}
            onChange={(e) => setRate(Number(e.target.value))}
          >
            {rates.map((r) => (
              <option key={r} value={r}>
                {r}×
              </option>
            ))}
          </select>
        </label>
        <output className="replay-phase">
          {time >= s.end_time_s
            ? eventName({ kind: "end", time }, s.landed)
            : t(phases[frame.phase].label)}
        </output>
        <label className="time-slider">
          {t("선택 시간")}
          <input
            type="range"
            min={s.start_time_s}
            max={s.end_time_s}
            step="any"
            value={time}
            onChange={(e) => setTime(e.target.valueAsNumber)}
          />
          <output>{time.toFixed(2)} s</output>
        </label>
      </section>
      <div className="metrics live-gauges">
        {gauges.map(([key, label, unit, digits]) => (
          <span key={key}>
            {key === "ground_clearance_m" && s.ground_model !== "terrain"
              ? t("기준 평면까지")
              : t(label)}{" "}
            <strong>
              {Number.isFinite(v[key])
                ? `${v[key].toFixed(digits)} ${unit}`
                : "—"}
            </strong>
          </span>
        ))}
        {liveMulti.tethers.map((tet) => (
          <span key={`gauge-tension:${tet.lowerStageId}:${tet.upperStageId}`}>
            {t("줄 장력 · {0}", tet.name)}{" "}
            <strong>{tet.tension_n.toFixed(1)} N</strong>
          </span>
        ))}
        {liveMulti.tethers.map((tet) => (
          <span key={`gauge-dist:${tet.lowerStageId}:${tet.upperStageId}`}>
            {t("줄 끝단 거리 · {0}", tet.name)}{" "}
            <strong>
              {tet.distance_m.toFixed(2)} / {tet.length_m.toFixed(2)} m
            </strong>
          </span>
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
      {(s.stages?.length ?? 0) > 1 && (
        <p className="caption">
          {t("지도에서 분리된 하단은 점으로, 연결줄은 선으로 표시합니다.")}
        </p>
      )}
      <section aria-label={t("비행 이벤트")}>
        <div className="panel-toolbar">
          <h3>{t("비행 이벤트")}</h3>
          <button
            type="button"
            disabled={!previous}
            onClick={() => previous && setTime(previous.time)}
          >
            {t("이전 이벤트")}
          </button>
          <button
            type="button"
            disabled={!next}
            onClick={() => next && setTime(next.time)}
          >
            {t("다음 이벤트")}
          </button>
        </div>
        <table className="event-list">
          <tbody>
            {replay.events.map((e) => {
              const selected = Math.abs(e.time - time) < 0.001;
              return (
                <tr
                  key={e.kind + e.name + e.time}
                  className={selected ? "active-row" : undefined}
                >
                  <td>
                    <button
                      type="button"
                      className="text-button"
                      aria-pressed={selected}
                      onClick={() => setTime(e.time)}
                    >
                      {eventName(e, s.landed)}
                    </button>
                  </td>
                  <td>{e.time.toFixed(2)} s</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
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
    </>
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
  if (!query && run.multistage) {
    (run.multistage.tethers ?? []).forEach((_, idx) => {
      keys.push(
        `tether:${idx}:tension_n`,
        `tether:${idx}:distance_m`,
        `tether:${idx}:elongation_m`,
        `tether:${idx}:extension_rate_m_s`,
      );
    });
    (run.multistage.stages ?? []).slice(0, -1).forEach((_, idx) => {
      keys.push(`stage:${idx}:altitude_agl_m`, `stage:${idx}:speed_m_s`);
    });
  }
  const key = keys.includes(chosen) ? chosen : keys[0];
  const extraSeries = useMemo(() => {
    const multi = run.multistage;
    if (!multi) return null;
    if (key.startsWith("tether:")) {
      const [, idxText, field] = key.split(":");
      const track = (multi.tethers ?? [])[Number(idxText)];
      const col = track?.columns.indexOf(field) ?? -1;
      if (!track || col < 0) return null;
      return track.data.map((row) => ({ time: row[0], y: row[col] }));
    }
    if (key.startsWith("stage:")) {
      const [, idxText, field] = key.split(":");
      const track = (multi.stages ?? [])[Number(idxText)];
      if (!track) return null;
      return track.data.map((row) => ({
        time: row[0],
        y:
          field === "altitude_agl_m"
            ? row[3] - run.design.environment.elevation
            : Math.hypot(row[4], row[5], row[6]),
      }));
    }
    return null;
  }, [key, run]);
  const first =
    extraSeries?.[0]?.time ?? data.data[0]?.[0] ?? run.summary.start_time_s;
  const last =
    extraSeries?.at(-1)?.time ??
    data.data.at(-1)?.[0] ??
    run.summary.end_time_s;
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
    const series =
      extraSeries ??
      data.data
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
  }, [cols, data, key, start, end, span, run, replay, extraSeries]);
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
  const sampleExtraAt = (at: number): number | undefined => {
    if (!extraSeries?.length) return undefined;
    const clipped = clipSeries(extraSeries, at, at);
    if (clipped.length) return clipped[0].y;
    return at <= extraSeries[0].time
      ? extraSeries[0].y
      : extraSeries[extraSeries.length - 1].y;
  };
  const current = extraSeries ? sampleExtraAt(time) : frame?.values[key];
  const base =
    reference == null
      ? null
      : extraSeries
        ? sampleExtraAt(reference)
        : replay?.sample(reference)?.values[key];
  const extraMeta = extraChannelMeta(key, run);
  const gauge = gauges.find((g) => g[0] === key);
  const digits = extraMeta?.digits ?? gauge?.[3] ?? 3;
  const unit =
    extraMeta?.unit ??
    gauge?.[2] ??
    graphName(key, run).match(/\((.+)\)$/)?.[1];
  const show = (x: number) =>
    Math.abs(x) < 1e-6 ? "0" : Number(x.toPrecision(5)).toString();
  return (
    <section aria-label={t("비행 그래프")}>
      <label className="field chart-select">
        {t("그래프 변수")}
        <select value={key} onChange={(e) => choose(e.target.value)}>
          {keys.map((k) => (
            <option key={k} value={k}>
              {graphName(k, run)}
            </option>
          ))}
        </select>
      </label>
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
      {!plot.count && (
        <p role="status">
          {t("선택한 구간에 자료가 없습니다. 조회 범위를 변경하세요.")}
        </p>
      )}
      <svg
        className="chart replay-chart"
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
              stroke={i === 4 ? "#bcbcbc" : "#e4e4e4"}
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
              y="22"
              width={plot.x(to) - plot.x(from)}
              height="4"
              fill={phases[section.phase].color}
            />
          );
        })}
        <polyline
          points={plot.points}
          fill="none"
          stroke="#333333"
          strokeWidth="2"
        />
        {plot.single && (
          <circle
            cx={plot.x(plot.single.time)}
            cy={plot.y(plot.single.y)}
            r="4"
            fill="#333333"
          />
        )}
        {reference != null && reference >= start && reference <= end && (
          <line
            x1={plot.x(reference)}
            x2={plot.x(reference)}
            y1="26"
            y2="237"
            stroke="#333333"
          />
        )}
        {visible && plot.count > 0 && (
          <g>
            <line
              x1={plot.x(time)}
              x2={plot.x(time)}
              y1="26"
              y2="237"
              stroke="#777777"
              strokeDasharray="4 4"
            />
            {current != null &&
              current >= plot.min - 1e-6 &&
              current <= plot.max + 1e-6 && (
                <circle
                  cx={plot.x(time)}
                  cy={plot.y(current)}
                  r="5"
                  fill="#ffffff"
                  stroke="#222222"
                  strokeWidth="2"
                />
              )}
          </g>
        )}
      </svg>
      <div className="button-row">
        <button type="button" onClick={() => zoom(0.5)} disabled={span <= 0.05}>
          {t("확대")}
        </button>
        <button type="button" onClick={() => zoom(2)} disabled={!windowRange}>
          {t("축소")}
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
        <button
          type="button"
          onClick={() => setReference(reference == null ? time : null)}
        >
          {reference == null ? t("비교점 지정") : t("비교점 해제")}
        </button>
        {!visible && (
          <button type="button" onClick={() => setTime(start)}>
            {t("표시 구간으로 이동")}
          </button>
        )}
      </div>
      <p className="muted replay-reading">
        {graphName(key, run)}: {current?.toFixed(digits) ?? "—"}
        {reference != null && (
          <>
            {" "}
            · {reference.toFixed(2)} s → {time.toFixed(2)} s · Δt{" "}
            {(time - reference).toFixed(2)} s · Δ{" "}
            {base != null && current != null
              ? (current - base).toFixed(digits)
              : "—"}{" "}
            {unit}
          </>
        )}
      </p>
    </section>
  );
}
