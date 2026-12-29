import { t } from "../../lib/i18n";
import type { RecoveryReport, RecoveryStage } from "../../lib/types";
import { useWorkspace } from "../../workspace";

function value(x: number | null, digits = 1) {
  return x === null ? "—" : x.toFixed(digits);
}

function ApplyArea({
  stage,
  digest,
}: {
  stage: RecoveryStage;
  digest?: string;
}) {
  const { design, edit } = useWorkspace();
  const matches = design.components.flatMap((part, index) => {
    if (
      part.component_type !== "parachute" ||
      part.deployment.name !== stage.name
    )
      return [];
    const d = part.deployment;
    const area =
      d.cd_s ?? (d.drag_coefficient ?? 1.4) * Math.PI * d.radius ** 2;
    return [{ index, area }];
  });
  if (
    !stage.estimated_cd_s_m2 ||
    matches.length !== 1 ||
    !digest ||
    digest !== design.flight.record?.sha256 ||
    Math.abs(matches[0].area - stage.assumed_cd_s_m2) > 1e-8
  )
    return null;
  return (
    <button
      type="button"
      onClick={() =>
        edit(
          ["components", String(matches[0].index), "deployment", "cd_s"],
          stage.estimated_cd_s_m2,
        )
      }
    >
      {t("추정 면적 적용")}
    </button>
  );
}

export function RecoveryResults({
  report: r,
  recordDigest,
  terrain,
}: {
  report: RecoveryReport;
  recordDigest?: string;
  terrain: boolean;
}) {
  const landed = r.status === "touchdown_inferred";
  return (
    <section>
      <div className="panel-toolbar">
        <h2>{t("하강 기록 검증")}</h2>
        <strong>
          {landed
            ? t("착륙 추정")
            : r.status === "no_fix"
              ? t("하강 위치 없음")
              : t("착륙 미확인")}
        </strong>
      </div>
      {r.last_height_m != null && (
        <p>
          {t(
            "마지막 위치 기록 {0} s · 발사대 기준 {1} m",
            value(r.last_fix_s),
            value(r.last_height_m),
          )}
        </p>
      )}
      <p>
        {t("최고점 수평 차이 {0} m", value(r.apogee_error_xy_m))} ·{" "}
        {landed
          ? t("착륙 위치 차이 {0} m", value(r.landing_error_m))
          : t("마지막 동일 고도 위치 차이 {0} m", value(r.same_height_error_m))}
      </p>
      <p className="caption">
        {t(
          "GPS 공백 {0}회 · 제외 위치 {1}개 · 비교할 수 없는 값은 —로 표시합니다.",
          r.gaps,
          r.rejected_fixes,
        )}
      </p>
      {r.latest_landing_xy_m && (
        <p>
          {t(
            "마지막 위치로 갱신한 착륙 예상점 · 동 {0} m, 북 {1} m (착륙 오차 미산정)",
            value(r.latest_landing_xy_m[0]),
            value(r.latest_landing_xy_m[1]),
          )}
          {r.latest_uses_post_open_drift && (
            <small> · {t("낙하산 전개 후에도 GPS 이동 반영")}</small>
          )}
        </p>
      )}
      {terrain && r.status !== "no_fix" && (
        <p className="muted">
          {t(
            "지형을 적용한 실행에서는 하강 중 위치 갱신을 계산하지 않습니다. 갱신 결과를 보려면 발사장에서 지면 모델을 ‘발사 고도 평면’으로 바꾸고 다시 실행하세요. 이때 착륙 지점의 표고 차이는 반영되지 않습니다.",
          )}
        </p>
      )}
      {r.updates.length > 0 && (
        <>
          <div className="distribution-table">
            <table>
              <caption>
                {landed
                  ? t("하강 중 갱신한 착륙 위치의 오차 (m)")
                  : t("하강 중 갱신한 마지막 관측 고도의 위치 오차 (m)")}
              </caption>
              <thead>
                <tr>
                  <th>{t("갱신 고도 (m)")}</th>
                  <th>{t("기록 종료까지 (s)")}</th>
                  <th>{t("기준 궤적")}</th>
                  <th>{t("위치만 반영")}</th>
                  <th>{t("위치·하강·바람 반영")}</th>
                  <th>{t("갱신 좌표 (동, 북)")}</th>
                </tr>
              </thead>
              <tbody>
                {r.updates.map((u) => (
                  <tr key={u.gate_m}>
                    <th scope="row">{value(u.observed_height_m)}</th>
                    <td>{value(u.lead_s)}</td>
                    <td>{value(u.baseline_error_m)}</td>
                    <td>{value(u.position_only_error_m)}</td>
                    <td>
                      {value(u.updated_error_m)}
                      {u.stage_reset_error_m != null && (
                        <div className="caption">
                          {t(
                            "전개 시 초기화하면 {0} m",
                            value(u.stage_reset_error_m),
                          )}
                        </div>
                      )}
                    </td>
                    <td>{u.predicted_xy_m.map((x) => value(x)).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="caption">
            {t(
              "각 고도까지의 기록만 사용한 사후 재생입니다. 발사 전 예측과 구분하세요.",
            )}
            {r.updates.some((u) => u.stage_reset_error_m != null) && (
              <>
                {" "}
                {t(
                  "연속된 두 구간에서 계산과 GPS 이동이 크게 달라 낙하산 전개 후에도 GPS 이동을 반영했습니다. 시간과 하강 거리에 따라 반영 비율을 줄입니다.",
                )}
              </>
            )}
          </p>
        </>
      )}
      {!!r.stages.length && (
        <>
          <div className="distribution-table">
            <table>
              <caption>{t("낙하산별 하강 속도와 유효 항력 면적")}</caption>
              <thead>
                <tr>
                  <th>{t("낙하산")}</th>
                  <th>{t("계산 신호 / 전개 (s)")}</th>
                  <th>{t("실측 신호 / 전개 (s)")}</th>
                  <th>{t("계산 / 실측 (m/s)")}</th>
                  <th>{t("입력 / 추정 CdA (m²)")}</th>
                  <th>{t("후속 구간 시간 오차 (전 / 후, s)")}</th>
                </tr>
              </thead>
              <tbody>
                {r.stages.map((s) => (
                  <tr key={`${s.name}-${s.signal_s}`}>
                    <th scope="row">{s.name}</th>
                    <td>
                      {value(s.signal_s)} / {value(s.open_s)}
                    </td>
                    <td>
                      {value(s.measured_signal_s)} / {value(s.measured_open_s)}
                    </td>
                    <td>
                      {value(s.predicted_sink_m_s, 2)} /{" "}
                      {value(s.observed_sink_m_s, 2)}
                    </td>
                    <td>
                      {value(s.assumed_cd_s_m2, 3)} /{" "}
                      {value(s.estimated_cd_s_m2, 3)}{" "}
                      <ApplyArea stage={s} digest={recordDigest} />
                    </td>
                    <td>
                      {value(s.nominal_mae_s, 2)} / {value(s.scaled_mae_s, 2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="caption">
            {t(
              "첫 두 구간의 시간 비율을 이후 구간에 적용해 100 m당 평균 절대 오차를 비교합니다.",
            )}{" "}
            {t(
              "시각은 각 기록의 원래 시계 기준입니다. 두 구간 이상에서 추정하며 하강 질량이 없으면 계산 질량을 사용합니다. 적용 전 전개 구간과 질량을 확인하고 다른 비행에서 검증하세요.",
            )}
          </p>
        </>
      )}
      {!!r.bands.length && (
        <details>
          <summary>{t("100 m 구간별 하강 시간과 이동 속도 차이")}</summary>
          <div className="distribution-table">
            <table>
              <thead>
                <tr>
                  <th>{t("고도 구간 (m)")}</th>
                  <th>{t("계산 / 실측 (s)")}</th>
                  <th>{t("수평 차이 (m)")}</th>
                  <th>{t("실측 − 계산 (동, 북 m/s)")}</th>
                </tr>
              </thead>
              <tbody>
                {r.bands.map((b) => (
                  <tr key={b.lower_m}>
                    <th scope="row">
                      {b.upper_m} → {b.lower_m}
                    </th>
                    <td>
                      {value(b.predicted_s)} / {value(b.observed_s)}
                    </td>
                    <td>{value(b.position_error_m)}</td>
                    <td>
                      {b.drift_residual_m_s
                        ?.map((x) => value(x, 2))
                        .join(", ") ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}
