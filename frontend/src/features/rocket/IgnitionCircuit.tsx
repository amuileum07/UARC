import { ConfigFields } from "../../components/ConfigFields";
import { t } from "../../lib/i18n";
import { ignitionRows } from "../../lib/ignition";
import type { IgnitionConfig, IgnitionReport } from "../../lib/types";
import { useWorkspace } from "../../workspace";

// Example values for a 2S pack and a 1 ohm electric match, to be replaced.
const EXAMPLE: IgnitionConfig = {
  battery_voltage_v: 7.4,
  battery_voltage_std_v: 0.2,
  battery_resistance_ohm: 0.1,
  wire_length_m: 1,
  wire_awg: 24,
  connection_resistance_ohm: 0.1,
  connection_std_pct: 50,
  igniter_resistance_ohm: 1,
  igniter_std_pct: 10,
  required_current_a: 1,
};

export function IgnitionMargin({ report }: { report: IgnitionReport }) {
  return (
    <>
      <table>
        <caption>{t("점화 회로 하나의 계산 결과")}</caption>
        <tbody>
          {ignitionRows(report).map(([name, value]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {report.spare_resistance_ohm < 0 && (
        <p className="notice">
          {t(
            "편차가 없어도 필요한 점화 전류에 못 미칩니다. 배터리, 전선, 점화기를 다시 확인하세요.",
          )}
        </p>
      )}
    </>
  );
}

export function IgnitionCircuit() {
  const { design, edit, preview } = useWorkspace();
  const circuit = design.flight.ignition;
  const report = preview?.result.ignition;
  return (
    <fieldset>
      <legend>{t("낙하산 점화 회로")}</legend>
      <label className="check">
        <input
          type="checkbox"
          checked={!!circuit}
          onChange={(event) =>
            edit(
              ["flight", "ignition"],
              event.target.checked ? { ...EXAMPLE } : null,
            )
          }
        />
        {t("점화 전류 여유 계산")}
      </label>
      {circuit && (
        <>
          <p className="muted">
            {t(
              "처음 값은 예시입니다. 실제 회로에서 잰 값과 점화기 자료의 권장 점화 전류를 넣으세요. 접촉 저항에는 납땜, 커넥터, 스위치, 기판 저항을 모두 더합니다. 오래되거나 차가운 배터리는 내부 저항이 더 큽니다.",
            )}
          </p>
          <ConfigFields
            object={circuit}
            schemaName="IgnitionConfig"
            path={["flight", "ignition"]}
          />
          {report && <IgnitionMargin report={report} />}
          <p className="muted">
            {t(
              "낙하산마다 점화기 하나가 있는 회로를 쓰고, 배터리는 함께 쓴다고 가정합니다. 몬테카를로를 켜면 전류가 부족한 비행에서는 그 낙하산이 펴지지 않습니다. 모터 사출이나 예비 회로는 계산하지 않습니다. 결과가 좋아도 실제 회로로 지상 점화 시험을 하세요.",
            )}
          </p>
        </>
      )}
    </fieldset>
  );
}
