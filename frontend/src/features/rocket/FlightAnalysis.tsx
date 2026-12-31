import { t } from "../../lib/i18n";
import { ConfigFields } from "../../components/ConfigFields";
import { NumberField } from "../../components/Fields";
import type { MonteCarloConfig } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { SensorSettings } from "./SensorSettings";
import { MeasurementImport } from "./DesignTables";
import { FlightRecordImport } from "./FlightRecord";
import { IgnitionCircuit } from "./IgnitionCircuit";

// Same values as SPREAD in backend/scripts/validate_team_flights.py.
const RECOMMENDED_SPREAD = {
  wind_east_std_m_s: 2,
  wind_north_std_m_s: 2,
  mass_std_pct: 1,
  drag_std_pct: 15,
  thrust_std_pct: 5,
  rail_angle_std_deg: 1,
  parachute_drag_std_pct: 20,
  parachute_delay_std_s: 0.5,
};
const DEFAULT_MONTE_CARLO: MonteCarloConfig = {
  samples: 60,
  seed: 42,
  ...RECOMMENDED_SPREAD,
};

export function FlightAnalysis() {
  const { design, edit } = useWorkspace();
  const { sensors, monte_carlo: settings, terminate_on_apogee } = design.flight;
  return (
    <>
      <FlightRecordImport />
      <IgnitionCircuit />
      <fieldset>
        <legend>{t("몬테카를로 분석")}</legend>
        <label className="check">
          <input
            type="checkbox"
            checked={!!settings}
            onChange={(event) =>
              edit(
                ["flight", "monte_carlo"],
                event.target.checked ? { ...DEFAULT_MONTE_CARLO } : null,
              )
            }
          />
          {t("기준 비행 후 반복 계산")}
        </label>
        {settings && (
          <>
            <p className="muted">
              {t(
                "권장 표준편차는 형상 기반 항력(Mach 0–1.2)과 상용 모터를 쓸 때의 값입니다. 공개된 학생 로켓 11대 중 10대의 실제 최고 고도가 이 값으로 계산한 5~95% 범위에 들었습니다. 직접 측정한 값이 있으면 바꾸세요. 낙하산 값은 비행 자료로 확인하지 못했습니다.",
              )}
            </p>
            <button
              type="button"
              onClick={() =>
                edit(["flight", "monte_carlo"], {
                  ...settings,
                  ...RECOMMENDED_SPREAD,
                  measurements: null,
                })
              }
            >
              {t("권장 표준편차 적용")}
            </button>
            <p className="muted">
              {t(
                "바람 전환 높이가 0이면 모든 고도에서 같은 편차를 씁니다. 양수이면 발사대에서 전환 높이까지 지상과 상층의 독립 편차를 선형으로 섞습니다. 상층 표준편차는 두 방향에 각각 적용합니다. 질량은 모터를 제외하며, 관성도 같은 비율로 변합니다.",
              )}
            </p>
            <p className="muted">
              {t(
                "추력은 연소 시간을 유지한 채 곡선 전체가 커지거나 작아집니다. 발사각 오차는 두 직각 방향의 기울기입니다. 낙하산별 독립 표본을 끄면 항력과 지연 오차를 모든 낙하산에 공통으로 적용합니다. 점화 회로 계산을 켜면 전류 부족으로 인한 미전개도 반영합니다.",
              )}
            </p>
            <ConfigFields
              object={settings}
              schemaName="MonteCarloConfig"
              path={["flight", "monte_carlo"]}
              omit={[
                "measurements",
                ...(settings.wind_transition_m ? [] : ["upper_wind_std_m_s"]),
                ...(design.stages?.length ? [] : ["separation_std_pct"]),
              ]}
            />
            {!!design.stages?.length && (
              <p className="muted">
                {t(
                  "분리 힘 표준편차는 분리 임펄스나 화약 가스 에너지를 단마다 따로 바꿉니다. 화약이 약해 핀이 끊어지지 않은 표본은 분리 실패로 셉니다.",
                )}
              </p>
            )}
            <MeasurementImport settings={settings} />
            {terminate_on_apogee && (
              <p className="notice">
                {t("최고점에서 계산을 종료하면 착륙 분포를 볼 수 없습니다.")}
              </p>
            )}
          </>
        )}
      </fieldset>
      <fieldset>
        <legend>{t("센서 기록 · 기준 비행")}</legend>
        <SensorSettings />
        {sensors && (
          <>
            <NumberField
              label={t("센서 난수 시드")}
              integer
              value={sensors.seed ?? 0}
              onChange={(value) => edit(["flight", "sensors", "seed"], value)}
            />
            <p className="muted">
              {t(
                "기준 비행이 끝나면 궤적을 센서 주기에 맞춰 보간합니다. 가속도계와 자이로스코프는 6자유도에서 기체 축을 사용합니다. 기록은 비행 결과에서 CSV로 내보낼 수 있습니다.",
              )}
            </p>
          </>
        )}
      </fieldset>
    </>
  );
}
