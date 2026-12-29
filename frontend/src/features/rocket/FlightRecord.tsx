import { t } from "../../lib/i18n";
import { desktopApi } from "../../lib/bridge";
import { useWorkspace } from "../../workspace";
import { useDesignImport } from "./useDesignImport";

/** The multipliers in use, and why one of them may have stopped applying. */
export function CalibrationStatus() {
  const { design, edit, preview } = useWorkspace();
  const fitted = design.calibration;
  if (!fitted) return null;
  const used =
    preview?.design === design
      ? preview.result.mass_properties.fitted_factors
      : null;
  return (
    <div className="notice">
      <p title={fitted.sha256}>
        {t(
          "비행 기록 보정 · 항력 × {0} · 추력 × {1} · {2}",
          fitted.drag_factor.toFixed(3),
          fitted.thrust_factor.toFixed(3),
          fitted.filename,
        )}
      </p>
      <p className="muted">
        {t(
          "비행 계산에만 곱합니다. 항력표와 추력 곡선에는 원래 값이 표시됩니다. 질량, 핀, 표면을 고치면 배율을 다시 구하세요.",
        )}
      </p>
      {used && used[0] !== fitted.drag_factor && (
        <p role="alert">
          {t("항력 계산 방식이 바뀌어 항력 배율은 적용하지 않습니다.")}
        </p>
      )}
      {used && used[1] !== fitted.thrust_factor && (
        <p role="alert">
          {t("모터 추력이 바뀌어 추력 배율은 적용하지 않습니다.")}
        </p>
      )}
      <button type="button" onClick={() => edit(["calibration"], null)}>
        {t("보정 해제")}
      </button>
    </div>
  );
}

export function FlightRecordImport() {
  const { design, edit } = useWorkspace();
  const file = useDesignImport();
  const { record } = design.flight;
  const apogee = record?.climb.at(-1);
  return (
    <fieldset>
      <legend>{t("비행 기록과 비교")}</legend>
      <CalibrationStatus />
      <p className="muted">
        {t(
          "실제 비행의 고도계 기록을 넣고 실행하면 예측과 비교하고, 기록에 맞는 항력 배율과 추력 배율을 구합니다. 질량, 모터, 레일 방향, 날씨를 그 비행 때의 값으로 먼저 맞추세요.",
        )}
      </p>
      <details>
        <summary>{t("비행 기록 CSV 열 보기")}</summary>
        <p className="muted">
          {t(
            "선택 열 chute_signal과 chute_open에는 각각 신호와 완전 전개 시점에 낙하산 이름을 한 번씩 적으세요. descent_mass_kg에는 하강 질량을 넣을 수 있습니다.",
          )}
        </p>
        <p className="muted">
          {t(
            "time_s와 altitude_m 또는 altitude_ft에 발사 전부터의 시각과 발사대 기준 기압고도를 넣으세요. 하강 기록에는 east_m, north_m 또는 latitude_deg, longitude_deg를 추가할 수 있습니다. 위경도는 첫 유효 위치를 발사점으로 씁니다. GPS가 끊긴 행은 두 칸 모두 비우세요.",
          )}
        </p>
      </details>
      {record && apogee && (
        <p title={record.sha256}>
          {t(
            "{0} · {1}개 관측 · 최고 고도 {2} m · 상승 {3} s",
            record.filename,
            record.observations,
            apogee[1].toFixed(1),
            apogee[0].toFixed(1),
          )}
        </p>
      )}
      <div className="button-row">
        <button
          type="button"
          disabled={file.busy}
          onClick={() =>
            void file.open(
              async () => (await desktopApi()).import_flight_record(),
              (value) => edit(["flight", "record"], value),
            )
          }
        >
          {t("비행 기록 CSV 가져오기")}
        </button>
        {record && (
          <button
            type="button"
            onClick={() => edit(["flight", "record"], null)}
          >
            {t("비행 기록 제거")}
          </button>
        )}
      </div>
      {file.error && <p role="alert">{file.error}</p>}
    </fieldset>
  );
}
