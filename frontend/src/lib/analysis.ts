import { t } from "./i18n.ts";
import type {
  LandingRegion,
  MonteCarloTrial,
  SensorSuite,
  SensorSummary,
  StageDispersion,
} from "./types";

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

/** One stage's landing points in the shape of whole-flight trials. */
export function stageTrials(
  trials: MonteCarloTrial[],
  stage: StageDispersion,
): MonteCarloTrial[] {
  return trials.map((trial) => {
    const [x, y] = trial.stage_impacts_m?.[stage.order - 1] ?? [null, null];
    return {
      ...trial,
      impact_x_m: x,
      impact_y_m: y,
      unopened_parachutes: trial.unopened_parachutes?.filter((n) =>
        stage.parachutes?.includes(n),
      ),
    };
  });
}

export function landingPlot(
  trials: MonteCarloTrial[],
  region?: LandingRegion | null,
  observed?: [number, number] | null,
) {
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
  if (region) {
    const [x, y] = region.center_m;
    xs.push(x - region.radius95_m, x + region.radius95_m);
    ys.push(y - region.radius95_m, y + region.radius95_m);
  }
  if (observed) {
    xs.push(observed[0]);
    ys.push(observed[1]);
  }
  const cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  const cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  // A metre has the same length on both axes, including for a single impact.
  const metresPerPixel = Math.max(
    (Math.max(...xs) - Math.min(...xs)) / 200,
    (Math.max(...ys) - Math.min(...ys)) / 130,
    0.001,
  );
  const project = ([x, y]: [number, number]) => ({
    px: 175 + (x - cx) / metresPerPixel,
    py: 90 - (y - cy) / metresPerPixel,
  });
  return {
    observed: observed ? project(observed) : null,
    rings: region
      ? [region.radius50_m, region.radius90_m, region.radius95_m].map(
          (radius, i) => ({
            ...project(region.center_m),
            radius: radius / metresPerPixel,
            metres: radius,
            percent: [50, 90, 95][i],
            inside: observed
              ? Math.hypot(
                  observed[0] - region.center_m[0],
                  observed[1] - region.center_m[1],
                ) <= radius
              : null,
          }),
        )
      : [],
    west: cx - 110 * metresPerPixel,
    east: cx + 110 * metresPerPixel,
    south: cy - 75 * metresPerPixel,
    north: cy + 75 * metresPerPixel,
    points: points.map((point) => ({
      ...point,
      ...project([point.x, point.y]),
    })),
  };
}
