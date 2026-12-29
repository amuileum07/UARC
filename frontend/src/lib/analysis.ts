import { t } from "./i18n.ts";
import type { MonteCarloTrial, SensorSuite, SensorSummary } from "./types";

export const sensorOptions = [
  { kind: "barometer", label: "기압계", unit: "Pa", rate: 25 },
  { kind: "accelerometer", label: "가속도계", unit: "m/s²", rate: 100 },
  { kind: "gyroscope", label: "자이로스코프", unit: "rad/s", rate: 100 },
] as const;

export function toggleSensor(
  suite: SensorSuite | null | undefined,
  kind: SensorSummary["kind"],
  enabled: boolean,
): SensorSuite | null {
  const device = sensorOptions.find((option) => option.kind === kind);
  if (!device) throw new Error(t("알 수 없는 센서입니다."));
  const next: SensorSuite = {
    seed: suite ? (suite.seed ?? 0) : 42,
    ...suite,
    [kind]: enabled ? { sampling_rate_hz: device.rate } : null,
  };
  return sensorOptions.some((option) => next[option.kind]) ? next : null;
}

export function landingPlot(trials: MonteCarloTrial[]) {
  const points = trials.flatMap(
    ({ trial, impact_x_m: x, impact_y_m: y, unopened_parachutes: unopened }) =>
      typeof x !== "number" ||
      typeof y !== "number" ||
      !Number.isFinite(x) ||
      !Number.isFinite(y)
        ? []
        : [{ trial, x, y, unopened: !!unopened?.length }],
  );
  if (!points.length) return null;
  const xs = points.map(({ x }) => x);
  const ys = points.map(({ y }) => y);
  const cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  const cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  // A metre has the same length on both axes, including for a single impact.
  const metresPerPixel = Math.max(
    (Math.max(...xs) - Math.min(...xs)) / 200,
    (Math.max(...ys) - Math.min(...ys)) / 130,
    0.001,
  );
  return {
    west: cx - 110 * metresPerPixel,
    east: cx + 110 * metresPerPixel,
    south: cy - 75 * metresPerPixel,
    north: cy + 75 * metresPerPixel,
    points: points.map((point) => ({
      ...point,
      px: 175 + (point.x - cx) / metresPerPixel,
      py: 90 - (point.y - cy) / metresPerPixel,
    })),
  };
}
