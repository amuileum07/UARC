import type { MissingPart } from "./edit.ts";
import { t } from "./i18n.ts";

export interface RunStatus {
  state: "ready" | "busy" | "blocked";
  message: string;
}

const missingMessages: Record<MissingPart, string> = {
  airframe: "동체나 노즈 같은 외형 부품을 추가하세요.",
  motor: "비행 전 모터를 선택하세요.",
};

export interface RunInputs {
  problems: Record<string, string>;
  previewState: "empty" | "pending" | "ready" | "invalid";
  missing: MissingPart | null;
  elevationIssue: string;
  terrainBusy: boolean;
  terrainError: string;
  /** Online weather no longer matches the edited site, height or time. */
  weatherStale: boolean;
}

/** One answer for the run button, F5 and the status bar. */
export function runStatus(input: RunInputs): RunStatus {
  const { problems } = input;
  const fields = Object.keys(problems).filter((key) =>
    key.startsWith("field:"),
  );
  if (fields.length) {
    const others = fields.length > 1 ? t(" (외 {0}건)", fields.length - 1) : "";
    return { state: "blocked", message: `${problems[fields[0]]}${others}` };
  }
  if (input.previewState === "invalid")
    return {
      state: "blocked",
      message: problems.preview || t("설계 입력을 확인하세요."),
    };
  if (input.missing)
    return { state: "blocked", message: t(missingMessages[input.missing]) };
  if (input.terrainBusy)
    return { state: "busy", message: t("계산용 지형을 가져오는 중") };
  if (input.elevationIssue)
    return {
      state: "blocked",
      message: input.terrainError || input.elevationIssue,
    };
  if (input.weatherStale)
    return problems.weather
      ? { state: "blocked", message: problems.weather }
      : { state: "busy", message: t("기상 자료를 갱신하는 중") };
  if (input.previewState === "pending")
    return { state: "busy", message: t("미리보기 계산 중") };
  return { state: "ready", message: t("실행 준비됨") };
}

/** Failed actions the user must see even when the problems panel is closed.
 * Field, preview and weather problems persist and appear as the run status. */
export function actionAlerts(problems: Record<string, string>) {
  return Object.entries(problems).filter(
    ([key]) =>
      !key.startsWith("field:") && !["preview", "weather"].includes(key),
  );
}
