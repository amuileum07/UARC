import { useState } from "react";
import { ConfigFields } from "../../components/ConfigFields";
import { NumberField } from "../../components/Fields";
import { hasAirframe, newId } from "../../lib/edit";
import { t } from "../../lib/i18n";
import { marginText, stabilityLabels } from "../../lib/stability";
import {
  TETHER_PRESETS,
  addUpperStage,
  chargeEstimate,
  defaultEjectionCharge,
  defaultStageTether,
  disableMultiStage,
  enableMultiStage,
  removeStageById,
} from "../../lib/staging";
import type { TetherPresetKey } from "../../lib/staging";
import { createMotor, createTank, motorLabels } from "../../lib/templates";
import type { MotorKind } from "../../lib/templates";
import type {
  SeparationConfig,
  StageDesign,
  StageTetherConfig,
} from "../../lib/types";
import { useWorkspace } from "../../workspace";

function StageSeparationFields({
  stage,
  nextStage,
  stageIndex,
  hasMotor,
}: {
  stage: StageDesign;
  nextStage: StageDesign;
  stageIndex: number;
  hasMotor: boolean;
}) {
  const w = useWorkspace();
  const sep: SeparationConfig = stage.separation ?? {
    trigger: hasMotor ? "burnout" : "apogee",
    trigger_value: 0,
    delay_s: 0,
    impulse_n_s: 2.0,
  };
  const sepPath = ["stages", String(stageIndex), "separation"];
  const tether = sep.tether ?? null;
  const charge = sep.charge ?? null;
  const estimate = charge && chargeEstimate(charge);

  const updateSep = (patch: Partial<SeparationConfig>) => {
    const merged: SeparationConfig = { ...sep, ...patch };
    if (!merged.tether) Reflect.deleteProperty(merged, "tether");
    if (!merged.charge) Reflect.deleteProperty(merged, "charge");
    w.edit(sepPath, merged);
  };

  const updateTether = (patch: Partial<StageTetherConfig>) => {
    if (!tether) return;
    const merged: StageTetherConfig = { ...tether, ...patch };
    if (merged.breaking_tension_n == null)
      Reflect.deleteProperty(merged, "breaking_tension_n");
    updateSep({ tether: merged });
  };

  const assembledSpan = tether
    ? Math.abs(tether.upper_attachment_m - tether.lower_attachment_m)
    : 0;

  return (
    <fieldset>
      <legend>{t("{0} → {1} 분리 설정", stage.name, nextStage.name)}</legend>
      <label className="field">
        {t("분리 트리거")}
        <select
          value={sep.trigger ?? "burnout"}
          onChange={(e) => {
            const nextTrigger = e.target.value as NonNullable<
              SeparationConfig["trigger"]
            >;
            updateSep({
              trigger: nextTrigger,
              trigger_value:
                nextTrigger === "altitude_descent"
                  ? Math.max(100, sep.trigger_value || 100)
                  : nextTrigger === "time"
                    ? Math.max(1, sep.trigger_value || 2)
                    : 0,
            });
          }}
        >
          <option value="burnout" disabled={!hasMotor}>
            {t("모터 연소 종료 (burnout)")}
          </option>
          <option value="time">{t("발사 후 경과 시각 (s)")}</option>
          <option value="apogee">{t("최고점 도달 (apogee)")}</option>
          <option value="altitude_descent">
            {t("하강 중 지정 AGL 고도 (m)")}
          </option>
        </select>
      </label>
      {sep.trigger === "time" && (
        <NumberField
          label={t("분리 기준 시각")}
          unit="s"
          value={sep.trigger_value ?? 0}
          onChange={(v) => updateSep({ trigger_value: Math.max(0, v) })}
        />
      )}
      {sep.trigger === "altitude_descent" && (
        <NumberField
          label={t("분리 기준 하강 고도")}
          unit="m AGL"
          value={sep.trigger_value ?? 100}
          onChange={(v) => updateSep({ trigger_value: Math.max(0.1, v) })}
        />
      )}
      <NumberField
        label={t("분리 지연 시간")}
        unit="s"
        value={sep.delay_s ?? 0}
        onChange={(v) => updateSep({ delay_s: Math.max(0, v) })}
      />
      <label className="field">
        {t("분리 방식")}
        <select
          value={charge ? "charge" : "impulse"}
          onChange={(e) =>
            updateSep({
              charge:
                e.target.value === "charge"
                  ? defaultEjectionCharge(w.design, stage.id)
                  : undefined,
            })
          }
        >
          <option value="impulse">{t("분리 임펄스 직접 입력")}</option>
          <option value="charge">{t("화약 사출 (전단핀 · 가스 압력)")}</option>
        </select>
      </label>
      {!charge && (
        <NumberField
          label={t("분리 임펄스 · 스프링·화약")}
          unit="N·s"
          value={sep.impulse_n_s ?? 0}
          onChange={(v) => updateSep({ impulse_n_s: Math.max(0, v) })}
        />
      )}
      {charge && estimate && (
        <fieldset>
          <legend>{t("화약 사출")}</legend>
          <ConfigFields
            object={charge}
            schemaName="EjectionChargeConfig"
            path={[...sepPath, "charge"]}
          />
          <p
            className={
              estimate.margin != null && estimate.margin < 1
                ? "notice warning"
                : "muted"
            }
          >
            {t(
              "예상 최대 압력 {0} kPa · 미는 힘 {1} N · 버티는 힘 {2} N · 여유 {3}",
              (estimate.pressure_pa / 1000).toFixed(0),
              estimate.force_n.toFixed(0),
              estimate.held_n.toFixed(0),
              estimate.margin == null ? "—" : `${estimate.margin.toFixed(2)}×`,
            )}
          </p>
          <p className="muted">
            {t(
              "누설과 공기력을 뺀 어림값입니다. 핀 강도 기본값은 2-56 나일론 나사, 가스 에너지 기본값은 흔히 쓰는 사출 계산기의 값입니다. 실제 화약은 최대 40%쯤 더 셀 수 있으니 줄과 기체 하중은 300000 J/kg으로도 확인하고, 화약량은 반드시 지상 시험으로 정하세요.",
            )}
          </p>
        </fieldset>
      )}
      <NumberField
        label={t("미는 힘이 기체 축에서 벗어난 거리")}
        unit="m"
        value={sep.push_offset_m ?? 0}
        onChange={(v) => {
          const merged = { ...sep, push_offset_m: Math.max(0, v) };
          if (!merged.push_offset_m)
            Reflect.deleteProperty(merged, "push_offset_m");
          w.edit(sepPath, merged);
        }}
      />
      <label className="check">
        <input
          type="checkbox"
          checked={tether !== null}
          onChange={(e) =>
            updateSep({
              tether: e.target.checked
                ? defaultStageTether(w.design, stage.id, nextStage.id)
                : undefined,
            })
          }
        />
        {t("분리 후에도 줄(쇼크코드·테더)로 연결 유지")}
      </label>
      {tether && (
        <fieldset>
          <legend>{t("연결줄 물성 · 파단 조건")}</legend>
          <div className="button-row">
            {(Object.keys(TETHER_PRESETS) as TetherPresetKey[]).map((key) => {
              const preset = TETHER_PRESETS[key];
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() =>
                    updateTether({
                      stiffness_n_m: preset.stiffness_n_m,
                      damping_ratio: preset.damping_ratio,
                      breaking_tension_n: preset.breaking_tension_n,
                    })
                  }
                >
                  {t(preset.label)}
                </button>
              );
            })}
          </div>
          <NumberField
            label={t("줄 자연 길이")}
            unit="m"
            value={tether.length_m}
            onChange={(v) => updateTether({ length_m: Math.max(0.01, v) })}
          />
          <NumberField
            label={t("축 방향 강성 k")}
            unit="N/m"
            value={tether.stiffness_n_m}
            onChange={(v) => updateTether({ stiffness_n_m: Math.max(1, v) })}
          />
          <NumberField
            label={t("감쇠비 ζ (0~2)")}
            unit=""
            value={tether.damping_ratio ?? 0.15}
            onChange={(v) =>
              updateTether({ damping_ratio: Math.min(2, Math.max(0, v)) })
            }
          />
          <NumberField
            label={t("하단 부착 위치 · 기체 좌표")}
            unit="m"
            value={tether.lower_attachment_m}
            onChange={(v) => updateTether({ lower_attachment_m: v })}
          />
          <NumberField
            label={t("상단 부착 위치 · 기체 좌표")}
            unit="m"
            value={tether.upper_attachment_m}
            onChange={(v) => updateTether({ upper_attachment_m: v })}
          />
          <p className="muted">
            {t(
              "조립 상태 부착점 간격 {0} m · 여유 길이 {1} m · 500 N 하중 시 신장 {2} m",
              assembledSpan.toFixed(3),
              (tether.length_m - assembledSpan).toFixed(3),
              (500 / tether.stiffness_n_m).toFixed(3),
            )}
          </p>
          <label className="check">
            <input
              type="checkbox"
              checked={tether.breaking_tension_n != null}
              onChange={(e) =>
                updateTether({
                  breaking_tension_n: e.target.checked ? 5000 : undefined,
                })
              }
            />
            {t("줄 파단 하중 지정 (안전율·파단 판정)")}
          </label>
          {tether.breaking_tension_n != null && (
            <>
              <NumberField
                label={t("파단 하중")}
                unit="N"
                value={tether.breaking_tension_n}
                onChange={(v) =>
                  updateTether({ breaking_tension_n: Math.max(1, v) })
                }
              />
              <label className="check">
                <input
                  type="checkbox"
                  checked={tether.rupture_on_exceed ?? true}
                  onChange={(e) =>
                    updateTether({ rupture_on_exceed: e.target.checked })
                  }
                />
                {t(
                  "파단 하중 초과 시 줄 끊어짐 적용 (끄면 최대 과하중만 기록)",
                )}
              </label>
            </>
          )}
        </fieldset>
      )}
    </fieldset>
  );
}

function UpperStagePropulsion({
  stage,
  stageIndex,
}: {
  stage: StageDesign;
  stageIndex: number;
}) {
  const w = useWorkspace();
  const [tab, setTab] = useState<"motor" | "tanks">("motor");
  const motor = stage.motor ?? null;
  const kind = motor?.motor_type || (motor ? "generic" : "none");
  const canTank = kind === "liquid" || kind === "hybrid";
  const schemaName = {
    generic: "GenericMotorConfig",
    solid: "SolidMotorConfig",
    liquid: "LiquidMotorConfig",
    hybrid: "HybridMotorConfig",
    none: "",
  }[kind];
  const stagePath = ["stages", String(stageIndex)];

  return (
    <fieldset>
      <legend>{t("{0} 상단 추진 · 점화", stage.name)}</legend>
      <label className="field">
        {t("상단 모터 종류")}
        <select
          value={kind}
          onChange={(e) => {
            const next = e.target.value;
            w.change((old) => {
              const list = [...(old.stages ?? [])];
              const cur = { ...list[stageIndex] };
              if (next === "none") {
                Reflect.deleteProperty(cur, "motor");
                Reflect.deleteProperty(cur, "tanks");
                if (cur.separation?.trigger === "burnout") {
                  cur.separation = { ...cur.separation, trigger: "apogee" };
                }
              } else if (Object.hasOwn(motorLabels, next)) {
                const mType = next as MotorKind;
                const needsTanks = mType === "liquid" || mType === "hybrid";
                cur.motor = createMotor(mType, motor);
                if (needsTanks)
                  cur.tanks = cur.tanks?.length ? cur.tanks : [createTank()];
                else Reflect.deleteProperty(cur, "tanks");
              }
              list[stageIndex] = cur;
              return { ...old, stages: list };
            });
          }}
        >
          <option value="none">{t("모터 없음 · 무추진 분리체")}</option>
          {Object.entries(motorLabels).map(([type, label]) => (
            <option key={type} value={type}>
              {t(label)}
            </option>
          ))}
        </select>
      </label>
      {motor && (
        <>
          <NumberField
            label={t("분리 후 점화 지연")}
            unit="s"
            value={stage.ignition_delay_s ?? 0}
            onChange={(v) =>
              w.edit([...stagePath, "ignition_delay_s"], Math.max(0, v))
            }
          />
          <label className="check">
            <input
              type="checkbox"
              checked={stage.max_ignition_tilt_deg != null}
              onChange={(e) =>
                w.edit(
                  [...stagePath, "max_ignition_tilt_deg"],
                  e.target.checked ? 35 : null,
                )
              }
            />
            {t("기울기 초과 시 상단 점화 차단 (안전 게이트)")}
          </label>
          {stage.max_ignition_tilt_deg != null && (
            <NumberField
              label={t("점화 허용 최대 기울기")}
              unit="°"
              value={stage.max_ignition_tilt_deg}
              onChange={(v) =>
                w.edit(
                  [...stagePath, "max_ignition_tilt_deg"],
                  Math.min(180, Math.max(1, v)),
                )
              }
            />
          )}
          <NumberField
            label={t("상단 모터 장착 위치")}
            unit="m"
            value={stage.motor_position ?? 0}
            onChange={(v) => w.edit([...stagePath, "motor_position"], v)}
          />
          {canTank && (
            <fieldset className="segmented" aria-label={t("상단 추진 탭")}>
              <button
                type="button"
                aria-pressed={tab === "motor"}
                onClick={() => setTab("motor")}
              >
                {t("모터")}
              </button>
              <button
                type="button"
                aria-pressed={tab === "tanks"}
                onClick={() => setTab("tanks")}
              >
                {t("탱크")}
              </button>
            </fieldset>
          )}
          {(!canTank || tab === "motor") && (
            <ConfigFields
              key={kind}
              schemaName={schemaName}
              object={motor}
              path={[...stagePath, "motor"]}
            />
          )}
          {canTank && tab === "tanks" && (
            <div>
              {(stage.tanks || []).map((tank, tIdx) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: tank list has no stable IDs and no reordering.
                <fieldset key={`${stage.id}:tank:${tIdx}`}>
                  <legend>{t("탱크 {0}", tIdx + 1)}</legend>
                  <ConfigFields
                    object={tank}
                    schemaName="MassBasedTankConfig"
                    path={[...stagePath, "tanks", String(tIdx)]}
                  />
                  <button
                    type="button"
                    disabled={(stage.tanks?.length || 0) <= 1}
                    onClick={() =>
                      w.edit(
                        [...stagePath, "tanks"],
                        stage.tanks?.filter((_, j) => j !== tIdx),
                      )
                    }
                  >
                    {t("이 탱크 삭제")}
                  </button>
                </fieldset>
              ))}
              <button
                type="button"
                onClick={() =>
                  w.edit(
                    [...stagePath, "tanks"],
                    [...(stage.tanks || []), createTank()],
                  )
                }
              >
                {t("탱크 추가")}
              </button>
            </div>
          )}
        </>
      )}
    </fieldset>
  );
}

export function StagesEditor() {
  const w = useWorkspace();
  const stages = w.design.stages ?? [];
  const reportStages = w.preview?.result.mass_properties.stages ?? [];
  const stabilityStages = w.preview?.result.stability?.stages ?? [];

  if (stages.length < 2) {
    return (
      <>
        <h2>{t("다단 · 분리 · 연결줄")}</h2>
        <p className="muted">
          {t(
            "현재는 단일 단 로켓입니다. 2단~4단 추진 로켓이나, 대회 규정에 따라 분리 후에도 줄(쇼크코드·테더)로 연결된 상태로 하강하는 다중 분리 기체를 시뮬레이션할 수 있습니다.",
          )}
        </p>
        <button
          type="button"
          className="primary"
          disabled={!hasAirframe(w.design)}
          title={
            hasAirframe(w.design)
              ? undefined
              : t("동체나 노즈 같은 외형 부품을 추가하세요.")
          }
          onClick={() =>
            w.change((old) =>
              enableMultiStage(old, {
                stage1Id: "stage_1",
                stage2Id: "stage_2",
                stage1Name: t("1단 · 하단"),
                stage2Name: t("2단 · 상단"),
                boosterTubeId: newId(),
                boosterTubeName: t("1단 부스터 동체"),
                materialId: newId(),
                materialName: t("사용자 재질"),
              }),
            )
          }
        >
          {t("2단 분리 설정 시작")}
        </button>
      </>
    );
  }

  return (
    <>
      <h2>{t("다단 · 분리 · 연결줄")}</h2>
      <p className="muted">
        {t(
          "1단(하단)부터 최상단 순서입니다. 각 부품의 소속 단은 왼쪽 부품 목록의 속성 화면에서 바꿀 수 있으며, 각 단에는 최소 하나 이상의 동체 또는 공력면이 포함되어야 합니다.",
        )}
      </p>
      <div className="button-row">
        <button
          type="button"
          disabled={stages.length >= 4 || w.design.components.length >= 64}
          onClick={() => {
            const nextOrder = stages.length + 1;
            w.change((old) =>
              addUpperStage(old, {
                stageId: `stage_${newId().slice(0, 8)}`,
                stageName: t("{0}단 · 상단", nextOrder),
                tubeId: newId(),
                tubeName: t("{0}단 동체", nextOrder),
                materialId: newId(),
                materialName: t("사용자 재질"),
              }),
            );
          }}
        >
          {t("상단 추가 (최대 4단)")}
        </button>
        <button
          type="button"
          className="danger"
          onClick={() => w.change(disableMultiStage)}
        >
          {t("단일 단으로 되돌리기")}
        </button>
      </div>

      {stages.map((stage, idx) => {
        const assigned = w.design.components.filter(
          (c) => c.stage_id === stage.id,
        );
        const massInfo = reportStages.find((r) => r.id === stage.id);
        const stabInfo = stabilityStages.find((s) => s.stage_id === stage.id);
        const hasMotor = idx === 0 ? !!w.design.motor : !!stage.motor;
        return (
          <fieldset key={stage.id}>
            <legend>
              {stage.name} ({assigned.length})
            </legend>
            <label className="field">
              {t("단 이름")}
              <input
                value={stage.name}
                maxLength={128}
                onChange={(e) =>
                  w.edit(
                    ["stages", String(idx), "name"],
                    e.target.value || stage.id,
                  )
                }
              />
            </label>
            <p className="muted">
              {t(
                "소속 부품 {0}개: {1}",
                assigned.length,
                assigned.map((c) => c.name || c.id).join(", ") || "—",
              )}
            </p>
            {massInfo && (
              <p className="muted">
                {t(
                  "단 기체 질량 {0} kg · CG {1} m",
                  massInfo.mass_kg.toFixed(3),
                  massInfo.center_of_mass_m.toFixed(4),
                )}
                {stabInfo && (
                  <span>
                    {" "}
                    · {t("정안정 여유")}{" "}
                    <strong>
                      {marginText({
                        mach: 0.3,
                        ...stabInfo,
                      })}{" "}
                      ({t(stabilityLabels[stabInfo.status])})
                    </strong>
                  </span>
                )}
              </p>
            )}
            {idx === 0 ? (
              <p className="muted">
                {t("1단 모터는 왼쪽 [◈ 모터 · 추진제] 메뉴에서 편집합니다.")}{" "}
                <button
                  type="button"
                  className="text-button"
                  onClick={() => w.setSelection("motor")}
                >
                  {t("1단 모터 열기")}
                </button>
              </p>
            ) : (
              <UpperStagePropulsion stage={stage} stageIndex={idx} />
            )}
            {idx < stages.length - 1 && (
              <StageSeparationFields
                stage={stage}
                nextStage={stages[idx + 1]}
                stageIndex={idx}
                hasMotor={hasMotor}
              />
            )}
            {stages.length > 2 && (
              <button
                type="button"
                className="danger"
                onClick={() =>
                  w.change((old) => removeStageById(old, stage.id))
                }
              >
                {t("이 단 삭제 (부품은 인접 단으로 이동)")}
              </button>
            )}
          </fieldset>
        );
      })}
    </>
  );
}
