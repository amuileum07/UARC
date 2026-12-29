import { t } from "./i18n.ts";
import type { IgnitionReport, MonteCarloTrial } from "./types";

/** Share of failed samples. No failure is not shown as an exact zero. */
export function failureShare({ failures, samples }: IgnitionReport) {
  if (!failures) return t("{0}번 중 0번", samples.toLocaleString("en-US"));
  const share = (100 * failures) / samples;
  return t(
    "{0}번 중 {1}번 ({2}%)",
    samples.toLocaleString("en-US"),
    failures.toLocaleString("en-US"),
    share >= 0.1 ? share.toFixed(1) : share.toPrecision(1),
  );
}

export function ignitionRows(r: IgnitionReport): [string, string][] {
  return [
    [t("점화 전류"), `${r.current_a.toFixed(2)} A`],
    [t("점화 전류 하위 5%"), `${r.p05_current_a.toFixed(2)} A`],
    [t("필요한 전류"), `${r.required_current_a} A`],
    [
      t("전체 저항 (전선)"),
      `${r.total_resistance_ohm.toFixed(2)} Ω (${r.wire_resistance_ohm.toFixed(3)} Ω)`,
    ],
    [t("더 늘어도 되는 저항"), `${r.spare_resistance_ohm.toFixed(2)} Ω`],
    [t("점화 중 배터리 전압"), `${r.battery_terminal_v.toFixed(2)} V`],
    [t("전류가 부족한 표본"), failureShare(r)],
  ];
}

export function unopenedTrials(trials: MonteCarloTrial[]) {
  return trials.filter((trial) => trial.unopened_parachutes?.length).length;
}
