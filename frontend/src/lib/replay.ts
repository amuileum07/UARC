import { lowerBoundTime, flightCoordinates } from "./geography.ts";
import { terrainHeight } from "./terrain.ts";
import { t } from "./i18n.ts";
import type { FlightSummary, RocketDesign, TelemetryResult } from "./types";

export const rates = [0.25, 0.5, 1, 2, 3, 5, 10, 30];
export const phases = {
  power: { label: "추진 상승", color: "#b65400" },
  coast: { label: "관성 상승", color: "#2464a6" },
  fall: { label: "자유 하강", color: "#222222" },
  canopy: { label: "낙하산 하강", color: "#137354" },
  unknown: { label: "비행", color: "#777777" },
};
export type Phase = keyof typeof phases;
export interface FlightEvent {
  kind:
    | "start"
    | "rail"
    | "ignition"
    | "burnout"
    | "separation"
    | "tetherTaut"
    | "tetherPeak"
    | "tetherRupture"
    | "speed"
    | "maxQ"
    | "apogee"
    | "trigger"
    | "open"
    | "end";
  time: number;
  name?: string;
}

export function eventName(event: FlightEvent, landed: boolean) {
  switch (event.kind) {
    case "start":
      return t("시작");
    case "rail":
      return t("레일 이탈");
    case "ignition":
      return event.name ? t("{0} 점화", event.name) : t("모터 점화");
    case "burnout":
      return event.name ? t("{0} 연소 종료", event.name) : t("연소 종료");
    case "separation":
      return t("{0} 분리", event.name);
    case "tetherTaut":
      return t("{0} 팽팽해짐", event.name);
    case "tetherPeak":
      return t("{0} 최대 장력", event.name);
    case "tetherRupture":
      return t("{0} 파단", event.name);
    case "speed":
      return t("최대 속도");
    case "maxQ":
      return "Max Q";
    case "apogee":
      return t("최고점");
    case "trigger":
      return t("{0} 신호", event.name);
    case "open":
      return t("{0} 전개", event.name);
    case "end":
      return landed ? t("착륙") : t("계산 종료");
  }
}

export function flightStages(design: RocketDesign, s: FlightSummary) {
  const events: FlightEvent[] = [];
  const add = (
    kind: FlightEvent["kind"],
    time?: number | null,
    name?: string,
  ) => {
    if (time != null && time >= s.start_time_s && time <= s.end_time_s)
      events.push({ kind, time, name });
  };
  const burn = design.motor?.burn_time;
  const ignition = s.burn_start_time_s ?? (Array.isArray(burn) ? burn[0] : 0);
  const burnout = s.burn_end_time_s ?? (Array.isArray(burn) ? burn[1] : burn);
  const stageSummaries = s.stages ?? [];
  const burnWindows: Array<[number, number]> =
    stageSummaries.length > 0
      ? stageSummaries.flatMap((st) =>
          st.ignition_time_s != null && st.burn_end_time_s != null
            ? [[st.ignition_time_s, st.burn_end_time_s] as [number, number]]
            : [],
        )
      : burnout != null
        ? [[ignition, burnout]]
        : [];
  add("start", s.start_time_s);
  add("rail", s.rail_exit_time_s);
  if (stageSummaries.length > 0) {
    stageSummaries.forEach((st, idx) => {
      if (st.ignition_time_s != null && st.ignition_time_s > s.start_time_s)
        add("ignition", st.ignition_time_s, st.name);
      if (st.burn_end_time_s != null)
        add("burnout", st.burn_end_time_s, st.name);
      if (idx < stageSummaries.length - 1 && st.separation_time_s != null)
        add("separation", st.separation_time_s, st.name);
    });
  } else {
    if (ignition > s.start_time_s) add("ignition", ignition);
    add("burnout", burnout);
  }
  for (const tet of s.tethers ?? []) {
    add("tetherTaut", tet.first_taut_time_s, tet.name);
    if (
      tet.max_tension_time_s != null &&
      (tet.max_tension_n ?? 0) > 0 &&
      Math.abs(tet.max_tension_time_s - (tet.first_taut_time_s ?? -1)) > 1e-3
    )
      add("tetherPeak", tet.max_tension_time_s, tet.name);
    if (tet.ruptured) add("tetherRupture", tet.rupture_time_s, tet.name);
  }
  add("speed", s.max_speed_time_s);
  add("maxQ", s.max_q_time_s);
  add("apogee", s.apogee_time_s);
  for (const e of s.parachute_events) {
    add("trigger", e.trigger_time_s, e.name);
    const chute = design.components.find(
      (c) => c.component_type === "parachute" && c.deployment.name === e.name,
    );
    const lag =
      chute?.component_type === "parachute" ? chute.deployment.lag : undefined;
    add(
      "open",
      e.open_time_s ?? (lag != null ? e.trigger_time_s + lag : null),
      e.name,
    );
  }
  add("end", s.end_time_s);
  events.sort((a, b) => a.time - b.time);
  const opens = events.filter((e) => e.kind === "open");
  const phaseAt = (time: number): Phase => {
    if (opens.length && time >= opens[0].time) return "canopy";
    if (burnWindows.some(([b0, b1]) => time >= b0 && time < b1)) return "power";
    if (s.apogee_time_s != null && time >= s.apogee_time_s) return "fall";
    if (
      !stageSummaries.length &&
      ((design.motor && burnout == null) || time < ignition)
    )
      return "unknown";
    if (
      s.apogee_time_s == null &&
      (design.flight.initial_solution?.[6] ?? 0) < 0
    )
      return "fall";
    return "coast";
  };
  const sections: { start: number; end: number; phase: Phase }[] = [];
  for (let i = 1; i < events.length; i++) {
    const start = events[i - 1].time,
      end = events[i].time;
    if (end <= start) continue;
    const phase = phaseAt(start);
    const last = sections.at(-1);
    if (last?.phase === phase) last.end = end;
    else sections.push({ start, end, phase });
  }
  return { events, opens, phaseAt, sections };
}

export interface Segment {
  left: number;
  right: number;
  fraction: number;
}
export function bracket(times: number[], time: number): Segment {
  const right = Math.min(times.length - 1, lowerBoundTime(times, time));
  const left = right > 0 && time < times[right] ? right - 1 : right;
  return {
    left,
    right,
    fraction:
      left === right ? 0 : (time - times[left]) / (times[right] - times[left]),
  };
}

type PlotPoint = { time: number; y: number };

// A zoom window may be narrower than the gap between two samples.
// Clip the plotted polyline at each edge without extrapolating.
export function clipSeries(points: PlotPoint[], start: number, end: number) {
  if (!points.length) return [];
  const times = points.map((p) => p.time);
  const visible = points.filter((p) => p.time >= start && p.time <= end);
  function boundary(time: number) {
    const { left, right, fraction } = bracket(times, time);
    if (left === right) return null;
    return {
      time,
      y: points[left].y + (points[right].y - points[left].y) * fraction,
    };
  }
  const first = boundary(start);
  const last = boundary(end);
  if (first) visible.unshift(first);
  if (last && end !== start) visible.push(last);
  return visible;
}

// RocketPy uses scalar-first quaternions mapping body +Z (nose) into ENU.
export type Attitude = [number, number, number, number];
export function tiltDegrees(x: number, y: number) {
  return (
    (Math.acos(Math.max(-1, Math.min(1, 1 - 2 * (x * x + y * y)))) * 180) /
    Math.PI
  );
}

export function requiresAttitude(key: string) {
  return key === "angle_of_attack_deg" || /^e[0-3]$|^w[1-3]_rad_s$/.test(key);
}

export function slerp(a: Attitude, b: Attitude, f: number): Attitude | null {
  const u = Math.hypot(...a),
    v = Math.hypot(...b);
  if (!(u > 1e-9 && v > 1e-9)) return null;
  const dot = a.reduce((sum, x, i) => sum + x * b[i], 0) / (u * v);
  const angle = Math.acos(Math.min(1, Math.abs(dot)));
  const weight = (p: number) =>
    angle < 1e-5 ? p : Math.sin(p * angle) / Math.sin(angle);
  const p = weight(1 - f) / u,
    q = (weight(f) * (dot < 0 ? -1 : 1)) / v;
  const c = a.map((x, i) => x * p + b[i] * q);
  const len = Math.hypot(...c);
  return [c[0] / len, c[1] / len, c[2] / len, c[3] / len];
}
export function replaySource(
  design: RocketDesign,
  summary: FlightSummary,
  data: TelemetryResult,
) {
  const stages = flightStages(design, summary);
  const index = Object.fromEntries(data.columns.map((key, i) => [key, i]));
  const times = data.data.map((row) => row[index.time_s]);
  const env = design.environment;
  const sixDof = design.flight.simulation_mode !== "3 DOF";
  function sample(time: number) {
    if (!times.length) return null;
    time = Math.max(times[0], Math.min(times[times.length - 1], time));
    const segment = bracket(times, time);
    const { left, right, fraction: f } = segment;
    const a = data.data[left],
      b = data.data[right];
    const values: Record<string, number> = {};
    data.columns.forEach((key, i) => {
      if (!sixDof && requiresAttitude(key)) return;
      values[key] = a[i] + (b[i] - a[i]) * f;
    });
    const quat = (row: number[]): Attitude => [
      row[index.e0],
      row[index.e1],
      row[index.e2],
      row[index.e3],
    ];
    const attitude = sixDof ? slerp(quat(a), quat(b), f) : null;
    if (attitude) {
      attitude.forEach((v, i) => {
        values[`e${i}`] = v;
      });
      values.tilt_deg = tiltDegrees(attitude[1], attitude[2]);
    }
    values.altitude_agl_m = values.z_asl_m - env.elevation;
    values.speed_m_s = Math.hypot(values.vx_m_s, values.vy_m_s, values.vz_m_s);
    if (values.ground_clearance_m == null) {
      const grid = env.terrain;
      if (summary.ground_model !== "terrain")
        values.ground_clearance_m = values.altitude_agl_m;
      else if (
        grid &&
        grid.reference === env.elevation_reference &&
        Math.hypot(values.x_m, values.y_m) <= 10000
      ) {
        const [lat, lon] = flightCoordinates(
          env.latitude,
          env.longitude,
          values.x_m,
          values.y_m,
        );
        const ground = terrainHeight(grid, lat, lon);
        if (ground != null) values.ground_clearance_m = values.z_asl_m - ground;
      }
    }
    const phase = stages.phaseAt(time);
    if (!attitude || phase === "canopy" || values.airspeed_m_s <= 1e-6)
      delete values.angle_of_attack_deg;
    return {
      time,
      values,
      segment,
      attitude,
      phase,
      canopies: stages.opens.filter((e) => e.time <= time).length,
    };
  }
  return { times, ...stages, sample, sixDof };
}
export type Replay = ReturnType<typeof replaySource>;
export type Frame = NonNullable<ReturnType<Replay["sample"]>>;
