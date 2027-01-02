import { desktopApi } from "../../lib/bridge";
import { t } from "../../lib/i18n";
import type { FlightSummary } from "../../lib/types";
import { useWorkspaceActions } from "../../workspace";

const fmt = (
  value: number | null | undefined,
  unit: string,
  digits = 1,
): string => (value == null ? "—" : `${value.toFixed(digits)} ${unit}`);

export function StageResults({
  runId,
  summary,
}: {
  runId: string;
  summary: FlightSummary;
}) {
  const { act } = useWorkspaceActions();
  const stages = summary.stages ?? [];
  const tethers = summary.tethers ?? [];
  const joints = summary.separations ?? [];
  if (!stages.length && !tethers.length) return null;

  return (
    <section aria-label={t("다단 · 연결줄 시뮬레이션 결과")}>
      {joints.length > 0 && (
        <div>
          <div className="panel-toolbar">
            <h3>{t("분리 결과")}</h3>
          </div>
          {joints.map((joint) => (
            <fieldset key={joint.lower_stage_id}>
              <legend>{joint.name}</legend>
              {!joint.separated && (
                <p className="notice warning" role="alert">
                  {(joint.margin ?? 1) < 1
                    ? t(
                        "경고: 화약이 약해 전단핀이 끊어지지 않았습니다. 단이 붙은 채로 비행했고 상단 모터도 점화되지 않았습니다.",
                      )
                    : t(
                        "경고: 핀은 끊어졌지만 결합부가 끝까지 빠지지 않았습니다. 단이 붙은 채로 비행했고 상단 모터도 점화되지 않았습니다.",
                      )}
                </p>
              )}
              {joint.recontact_time_s != null && (
                <p className="notice warning" role="alert">
                  {t(
                    "주의: 분리 {0} s 뒤 두 단이 결합 상태보다 가까워집니다. 부딪힐 수 있으니 분리 힘이나 점화 지연을 확인하세요.",
                    (joint.recontact_time_s - joint.time_s).toFixed(2),
                  )}
                </p>
              )}
              <div className="metrics">
                <span>
                  {t("분리 명령 시각")}{" "}
                  <strong>{fmt(joint.time_s, "s", 2)}</strong>
                </span>
                <span>
                  {t("벌어지는 속도")}{" "}
                  <strong>{fmt(joint.relative_speed_m_s, "m/s", 2)}</strong>
                </span>
                <span>
                  {t("분리 임펄스")}{" "}
                  <strong>{fmt(joint.impulse_n_s, "N·s", 2)}</strong>
                </span>
                <span>
                  {t("공기력·추력이 벌리는 힘")}{" "}
                  <strong>{fmt(joint.pull_n, "N")}</strong>
                </span>
                {joint.method === "charge" && (
                  <>
                    <span>
                      {t("최대 압력")}{" "}
                      <strong>
                        {fmt((joint.peak_pressure_pa ?? 0) / 1000, "kPa", 0)}
                      </strong>
                    </span>
                    <span>
                      {t("핀·마찰 대비 여유")}{" "}
                      <strong>
                        {joint.margin == null
                          ? "—"
                          : `${joint.margin.toFixed(2)}×`}
                      </strong>
                    </span>
                    {joint.stroke_time_s != null && (
                      <span>
                        {t("빠지는 데 걸린 시간")}{" "}
                        <strong>
                          {(joint.stroke_time_s * 1000).toFixed(1)} ms
                        </strong>
                      </span>
                    )}
                  </>
                )}
              </div>
            </fieldset>
          ))}
        </div>
      )}
      {tethers.length > 0 && (
        <div>
          <div className="panel-toolbar">
            <h3>{t("연결줄 장력 · 신장 요약")}</h3>
            <button
              type="button"
              onClick={() =>
                void act(async () => {
                  await (await desktopApi()).export_csv(runId, "tethers");
                })
              }
            >
              {t("줄 장력 CSV 내보내기")}
            </button>
          </div>
          {tethers.map((tether) => {
            const overloaded =
              tether.safety_factor != null && tether.safety_factor < 1;
            return (
              <fieldset
                key={`${tether.lower_stage_id}:${tether.upper_stage_id}`}
              >
                <legend>{tether.name}</legend>
                {tether.ruptured && (
                  <p className="notice warning" role="alert">
                    {t(
                      "경고: {0} s에 파단 하중 ({1} N)에 도달해 연결줄이 끊어졌습니다. 이후 두 기체는 독립 자유 비행했습니다.",
                      tether.rupture_time_s?.toFixed(3) ?? "—",
                      tether.breaking_tension_n?.toFixed(1) ?? "—",
                    )}
                  </p>
                )}
                {!tether.ruptured && overloaded && (
                  <p className="notice warning" role="alert">
                    {t(
                      "경고: 최대 장력이 파단 하중을 초과했습니다 (안전율 {0}×). 더 강한 줄이나 긴 완충 길이를 검토하세요.",
                      tether.safety_factor?.toFixed(2) ?? "—",
                    )}
                  </p>
                )}
                <div className="metrics">
                  <span>
                    {t("최대 장력")}{" "}
                    <strong>
                      {(tether.max_tension_n ?? 0).toFixed(1)} N (
                      {((tether.max_tension_n ?? 0) / 9.80665).toFixed(1)} kgf)
                    </strong>
                  </span>
                  <span>
                    {t("최대 장력 시각")}{" "}
                    <strong>{fmt(tether.max_tension_time_s, "s", 3)}</strong>
                  </span>
                  <span>
                    {t("최초 팽팽해짐")}{" "}
                    <strong>{fmt(tether.first_taut_time_s, "s", 3)}</strong>
                  </span>
                  <span>
                    {t("팽팽해진 횟수")}{" "}
                    <strong>{t("{0}회", tether.taut_event_count ?? 0)}</strong>
                  </span>
                  <span>
                    {t("최대 스내치 속도")}{" "}
                    <strong>
                      {(tether.max_snatch_speed_m_s ?? 0).toFixed(2)} m/s
                    </strong>
                  </span>
                  <span>
                    {t("최대 신장량 · 변형률")}{" "}
                    <strong>
                      {(tether.max_elongation_m ?? 0).toFixed(3)} m (
                      {(tether.max_strain_pct ?? 0).toFixed(1)}%)
                    </strong>
                  </span>
                  <span>
                    {t("최대 부착점 거리")}{" "}
                    <strong>
                      {(tether.max_distance_m ?? 0).toFixed(2)} /{" "}
                      {tether.length_m.toFixed(2)} m
                    </strong>
                  </span>
                  <span>
                    {t("총 장력 임펄스")}{" "}
                    <strong>
                      {(tether.total_impulse_n_s ?? 0).toFixed(2)} N·s
                    </strong>
                  </span>
                  {tether.safety_factor != null && (
                    <span>
                      {t("안전율")}{" "}
                      <strong>{tether.safety_factor.toFixed(2)}×</strong>
                    </span>
                  )}
                </div>
              </fieldset>
            );
          })}
        </div>
      )}

      {stages.length > 0 && (
        <div>
          <div className="panel-toolbar">
            <h3>{t("단별 비행 · 착륙 요약")}</h3>
            <button
              type="button"
              onClick={() =>
                void act(async () => {
                  await (await desktopApi()).export_csv(runId, "stages");
                })
              }
            >
              {t("단별 궤적 CSV 내보내기")}
            </button>
          </div>
          <table>
            <caption className="sr-only">
              {t("단별 분리·추진·고도·착륙 결과")}
            </caption>
            <thead>
              <tr>
                <th>{t("단")}</th>
                <th>{t("분리 시각 · 고도")}</th>
                <th>{t("점화 · 연소 종료")}</th>
                <th>{t("최고 고도 AGL")}</th>
                <th>{t("최대 속도")}</th>
                <th>{t("착륙 거리 · 속도")}</th>
              </tr>
            </thead>
            <tbody>
              {stages.map((st) => {
                const dist =
                  st.impact_x_m != null && st.impact_y_m != null
                    ? Math.hypot(st.impact_x_m, st.impact_y_m)
                    : null;
                return (
                  <tr key={st.stage_id}>
                    <td>
                      <strong>{st.name}</strong>
                    </td>
                    <td>
                      {st.separated && st.separation_time_s != null
                        ? `${st.separation_time_s.toFixed(2)} s · ${fmt(st.separation_altitude_agl_m, "m")}`
                        : t("미분리")}
                    </td>
                    <td>
                      {st.ignition_inhibited
                        ? t("기울기 초과 차단")
                        : st.ignition_time_s != null
                          ? `${st.ignition_time_s.toFixed(2)} → ${fmt(st.burn_end_time_s, "s", 2)}`
                          : "—"}
                    </td>
                    <td>{fmt(st.apogee_agl_m, "m")}</td>
                    <td>{st.max_speed_m_s.toFixed(1)} m/s</td>
                    <td>
                      {st.landed
                        ? `${fmt(dist, "m")} · ${fmt(st.impact_speed_m_s, "m/s")}`
                        : t("미착륙")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {stages
            .filter(({ burn_end_time_s: end, parachute_events: events }) =>
              events?.some((e) => end != null && e.trigger_time_s < end),
            )
            .map((st) => (
              <p className="notice warning" key={st.stage_id}>
                {t(
                  "{0}: 연소가 끝나기 전에 낙하산이 펼쳐집니다. 분리·점화·전개 조건을 확인하세요.",
                  st.name,
                )}
              </p>
            ))}
        </div>
      )}
    </section>
  );
}
