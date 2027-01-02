import { t } from "../../lib/i18n";
import { useState } from "react";
import { desktopApi } from "../../lib/bridge";
import type { MeasurementEstimate, MonteCarloConfig } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { useDesignImport } from "./useDesignImport";

export function ComponentDragEditor() {
  const { design, edit, preview, previewState } = useWorkspace();
  const file = useDesignImport();
  const entries = design.component_drag ?? [];
  const radius =
    previewState === "ready" && preview?.design === design
      ? preview.result.simulation?.rocket.radius
      : null;
  const area = radius ? Math.PI * radius ** 2 : null;
  return (
    <fieldset>
      <legend>{t("부품 추가 항력 · SU2")}</legend>
      <p className="muted">
        {t(
          "같은 조건의 기본 형상과 부품 장착 형상을 비교한 CSV를 선택하세요. 이미 전체 항력에 포함한 부품은 제외하세요.",
        )}
      </p>
      <details>
        <summary>{t("입력 형식과 범위")}</summary>
        <p className="muted">
          {t(
            "mach, cd_base, cd_modified, reference_area_m2 네 열이 필요합니다. 각 부품은 고정된 형상을 가정합니다. 첫 Mach 미만은 첫 값을 유지하며 마지막 Mach를 넘으면 계산을 중단합니다.",
          )}
        </p>
      </details>
      {entries.map((entry, i) => (
        <div key={entry.sha256} className="library-panel">
          <strong title={entry.sha256}>{entry.filename}</strong>
          <p>{t("해석 면적 {0} m²", entry.reference_area_m2.toPrecision(5))}</p>
          <label className="field">
            {t("적용 구간")}
            <select
              value={entry.phase ?? "both"}
              onChange={(e) =>
                edit(["component_drag", String(i), "phase"], e.target.value)
              }
            >
              <option value="both">{t("연소 중·연소 후")}</option>
              <option value="power_off">{t("연소 후만")}</option>
            </select>
          </label>
          <details>
            <summary>
              {t("추가 항력표 · {0}개 지점", entry.mach_delta_cd.length)}
            </summary>
            <table>
              <thead>
                <tr>
                  <th>Mach</th>
                  <th>{t("해석 ΔCd")}</th>
                  <th>{t("기체 ΔCd")}</th>
                </tr>
              </thead>
              <tbody>
                {entry.mach_delta_cd.map(([mach, delta]) => (
                  <tr key={mach}>
                    <td>{mach}</td>
                    <td>{delta.toFixed(5)}</td>
                    <td>
                      {area
                        ? ((delta * entry.reference_area_m2) / area).toFixed(5)
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
          <button
            type="button"
            onClick={() =>
              edit(
                ["component_drag"],
                entries.filter((_, j) => j !== i),
              )
            }
          >
            {t("항력표 제거")}
          </button>
        </div>
      ))}
      <button
        type="button"
        disabled={file.busy || entries.length >= 8}
        onClick={() =>
          void file.open(
            async () => (await desktopApi()).import_component_drag(),
            (entry) => {
              if (entries.some((e) => e.sha256 === entry.sha256))
                throw new Error(t("이미 적용한 항력표입니다."));
              edit(["component_drag"], [...entries, entry]);
            },
          )
        }
      >
        {t("추가 항력 CSV 가져오기")}
      </button>
      {file.error && <p role="alert">{file.error}</p>}
    </fieldset>
  );
}

const DISPERSION_FIELDS = [
  ["wind_east_std_m_s", "동쪽 성분 (m/s)"],
  ["wind_north_std_m_s", "북쪽 성분 (m/s)"],
  ["mass_std_pct", "기체 질량 (%)"],
  ["drag_std_pct", "항력 (%)"],
] as const;

export function MeasurementImport({
  settings,
}: {
  settings: MonteCarloConfig;
}) {
  const { edit, design } = useWorkspace();
  const file = useDesignImport();
  const [pending, setPending] = useState<{
    input: typeof design;
    value: MeasurementEstimate;
  } | null>(null);
  const proposal = pending?.input === design ? pending.value : null;
  const estimate = proposal ?? settings.measurements;
  const path = ["flight", "monte_carlo"];
  return (
    <fieldset>
      <legend>{t("반복 측정값 비교")}</legend>
      <p className="muted">
        {t(
          "같은 조건에서 측정한 풍속과 모터 제외 질량, Cd의 표본 표준편차를 구합니다. 질량과 Cd는 평균 대비 백분율입니다.",
        )}
      </p>
      <details>
        <summary>{t("측정 CSV 열 보기")}</summary>
        <p className="muted">
          {t(
            "wind_east_m_s, wind_north_m_s, airframe_mass_kg, cd 열에 2개 이상의 관측값을 넣으세요.",
          )}
        </p>
      </details>
      <button
        type="button"
        disabled={file.busy}
        onClick={() =>
          void file.open(
            async () => (await desktopApi()).import_measurements(),
            (value) => setPending({ input: design, value }),
          )
        }
      >
        {t("측정 CSV 비교")}
      </button>
      {file.error && <p role="alert">{file.error}</p>}
      {estimate && (
        <>
          <p title={estimate.sha256}>
            {t("{0} · {1}개 관측", estimate.filename, estimate.observations)}
          </p>
          <table>
            <thead>
              <tr>
                <th>{t("표준편차")}</th>
                <th>{t("설정")}</th>
                <th>{t("측정")}</th>
              </tr>
            </thead>
            <tbody>
              {DISPERSION_FIELDS.map(([key, label]) => (
                <tr key={key}>
                  <th>{t(label)}</th>
                  <td>{(settings[key] ?? 0).toPrecision(4)}</td>
                  <td>{(estimate.dispersion[key] ?? 0).toPrecision(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="button-row">
            <button
              type="button"
              onClick={() => {
                edit(path, {
                  ...settings,
                  ...estimate.dispersion,
                  measurements: estimate,
                });
                setPending(null);
              }}
            >
              {t("측정 편차 적용")}
            </button>
            <button
              type="button"
              onClick={() => {
                if (proposal) setPending(null);
                else edit([...path, "measurements"], null);
              }}
            >
              {proposal ? t("비교 취소") : t("출처 제거 · 수치 유지")}
            </button>
          </div>
        </>
      )}
    </fieldset>
  );
}
