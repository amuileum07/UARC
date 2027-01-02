import { t, translateMessage } from "./i18n.ts";
import type { DesignPreview, StabilityReport } from "./types";

export const stabilityLabels: Record<StabilityReport["status"], string> = {
  stable: "안정",
  marginal: "여유 부족",
  unstable: "불안정",
  undefined: "계산 불가",
};

export function marginText(stability: StabilityReport): string {
  const { ignition, burnout, includes_motor } = stability;
  if (ignition.margin_calibers == null || burnout.margin_calibers == null)
    return "—";
  const first = ignition.margin_calibers.toFixed(2);
  return includes_motor
    ? `${first} → ${burnout.margin_calibers.toFixed(2)} cal`
    : `${first} cal`;
}

/** A design can be ready to simulate and still not be safe to fly. */
export function stabilityIssue(
  preview:
    | Pick<DesignPreview, "simulation" | "stability" | "stability_error">
    | undefined,
): string {
  // Without an airframe there is nothing to be stable yet.
  if (!preview || preview.simulation === null) return "";
  const { stability } = preview;
  if (!stability)
    return t(
      "안정 여유를 계산하지 못했습니다. {0}",
      translateMessage(preview.stability_error || ""),
    ).trim();
  const margin = stability.minimum_margin_calibers;
  if (stability.status === "undefined" || margin == null)
    return t(
      "안정 여유를 계산할 수 없습니다. 노즈·핀 같은 공력면을 확인하세요.",
    );
  if (stability.status === "unstable")
    return t(
      "불안정한 기체입니다. 압력중심이 무게중심보다 앞에 있습니다 (최소 여유 {0} cal).",
      margin.toFixed(2),
    );
  if (stability.status === "marginal")
    return t(
      "안정 여유가 1 cal보다 작습니다 (최소 {0} cal).",
      margin.toFixed(2),
    );
  for (const stage of (stability.stages ?? []).slice(1)) {
    const sMargin = stage.minimum_margin_calibers;
    if (!stage.includes_motor) continue;
    if (stage.status === "undefined" || sMargin == null)
      return t("{0}: 분리 후 상단 안정 여유를 계산할 수 없습니다.", stage.name);
    if (stage.status === "unstable")
      return t(
        "{0}: 분리 후 상단이 불안정합니다 (최소 여유 {1} cal).",
        stage.name,
        sMargin.toFixed(2),
      );
    if (stage.status === "marginal")
      return t(
        "{0}: 분리 후 상단 안정 여유가 1 cal보다 작습니다 (최소 {1} cal).",
        stage.name,
        sMargin.toFixed(2),
      );
  }
  return "";
}
