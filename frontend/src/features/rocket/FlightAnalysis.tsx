import { t } from "../../lib/i18n";
import { ConfigFields } from "../../components/ConfigFields";
import { NumberField } from "../../components/Fields";
import type { MonteCarloConfig } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { SensorSettings } from "./SensorSettings";
import { MeasurementImport } from "./DesignTables";

const EXAMPLE_MONTE_CARLO: MonteCarloConfig = {
  samples: 20,
  seed: 42,
  wind_east_std_m_s: 0.5,
  wind_north_std_m_s: 0.5,
  mass_std_pct: 2,
  drag_std_pct: 5,
};

export function FlightAnalysis() {
  const { design, edit } = useWorkspace();
  const { sensors, monte_carlo: settings, terminate_on_apogee } = design.flight;
  return (
    <>
      <fieldset>
        <legend>{t("몬테카를로 분석")}</legend>
        <label className="check">
          <input
            type="checkbox"
            checked={!!settings}
            onChange={(event) =>
              edit(
                ["flight", "monte_carlo"],
                event.target.checked ? { ...EXAMPLE_MONTE_CARLO } : null,
              )
            }
          />
          {t("기준 비행 후 반복 계산")}
        </label>
        {settings && (
          <>
            <p className="muted">
              {t(
                "처음 표시되는 표준편차는 예시입니다. 각 방향의 바람은 모든 고도에서 같은 양만큼 바뀝니다. 질량은 모터를 제외하며, 관성도 같은 비율로 변합니다.",
              )}
            </p>
            <ConfigFields
              object={settings}
              schemaName="MonteCarloConfig"
              path={["flight", "monte_carlo"]}
              omit={["measurements"]}
            />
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
