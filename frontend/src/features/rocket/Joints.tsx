import { t } from "../../lib/i18n";
import { useState } from "react";
import { NumberField } from "../../components/Fields";
import {
  axialOnly,
  createJoint,
  jointTargets,
  placed,
  withJointType,
} from "../../lib/assembly";
import type { Anchor } from "../../lib/assembly";
import { desktopApi } from "../../lib/bridge";
import type {
  AssemblyBody,
  AssemblyCheck,
  JointConfig,
  RocketDesign,
} from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { useDesignImport } from "./useDesignImport";

const typeLabels = {
  fixed: "고정",
  slider: "축 방향 이동",
  revolute: "축 둘레 회전",
} as const;

export function StationChoice({
  label,
  anchor,
  set,
}: {
  label: string;
  anchor: Anchor;
  set: (v: Anchor) => void;
}) {
  return (
    <label className="field">
      {label}
      <select value={anchor} onChange={(e) => set(e.target.value as Anchor)}>
        <option value="aft">{t("꼬리 쪽 끝")}</option>
        <option value="center">{t("무게중심")}</option>
        <option value="fore">{t("기수 쪽 끝")}</option>
      </select>
    </label>
  );
}

function Limits({
  value,
  unit,
  set,
}: {
  value: [number, number];
  unit: string;
  set: (value: [number, number]) => void;
}) {
  return (
    <>
      <NumberField
        label={t("허용 범위 최소")}
        unit={unit}
        value={value[0]}
        onChange={(next) => set([next, value[1]])}
      />
      <NumberField
        label={t("허용 범위 최대")}
        unit={unit}
        value={value[1]}
        onChange={(next) => set([value[0], next])}
      />
    </>
  );
}

export function JointEditor({
  part,
}: {
  part: RocketDesign["components"][number];
}) {
  const w = useWorkspace();
  const [choice, setChoice] = useState("");
  const joints = w.design.joints ?? [];
  const joint = joints.find((j) => j.component_id === part.id);
  const targets = jointTargets(w.design, part.id);
  const target = targets.find((c) => c.id === choice) ?? targets[0];
  const ready = w.previewState === "ready" && w.preview?.design === w.design;
  const report = ready ? w.preview?.result.mass_properties : undefined;
  const pose = report?.joints?.find((p) => p.component_id === part.id);
  const update = (next: JointConfig) =>
    w.edit(
      ["joints"],
      joints.map((j) => (j === joint ? next : j)),
    );
  if (!joint && !targets.length) return null;
  return (
    <fieldset>
      <legend>{t("조립 구속")}</legend>
      {joint ? (
        <>
          <p className="muted">
            {axialOnly(part)
              ? t(
                  "이 부품의 위치는 구속으로 계산합니다. 직접 입력한 위치는 구속을 해제할 때까지 쓰지 않습니다.",
                )
              : t(
                  "이 부품의 위치는 구속으로 계산합니다. 직접 입력한 위치와 축 외 위치는 구속을 해제할 때까지 쓰지 않습니다.",
                )}
          </p>
          {pose && (
            <p role="status">
              {t("계산된 위치 {0} m", Number(pose.position_m.toPrecision(7)))}
              {pose.offset_m?.some(Boolean) && (
                <>
                  {" "}
                  {t(
                    "· 축 외 {0} m",
                    pose.offset_m
                      .map((v) => Number(v.toPrecision(5)))
                      .join(", "),
                  )}
                </>
              )}
            </p>
          )}
          <label className="field">
            {t("구속 종류")}
            <select
              value={joint.joint_type ?? "fixed"}
              onChange={(e) =>
                update(
                  withJointType(
                    joint,
                    e.target.value as keyof typeof typeLabels,
                  ),
                )
              }
            >
              {Object.entries(typeLabels)
                .filter(([key]) => key !== "revolute" || !axialOnly(part))
                .map(([key, label]) => (
                  <option key={key} value={key}>
                    {t(label)}
                  </option>
                ))}
            </select>
          </label>
          <label className="field">
            {t("대상 부품")}
            <select
              value={joint.target_id}
              disabled={!report}
              onChange={(e) =>
                report &&
                update(
                  createJoint(w.design, report, part.id, e.target.value, joint),
                )
              }
            >
              {targets.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name || c.id}
                </option>
              ))}
            </select>
          </label>
          <StationChoice
            label={t("이 부품 기준점")}
            anchor={joint.anchor ?? "aft"}
            set={(anchor) => update({ ...joint, anchor })}
          />
          <StationChoice
            label={t("대상 기준점")}
            anchor={joint.target_anchor ?? "fore"}
            set={(target_anchor) => update({ ...joint, target_anchor })}
          />
          <NumberField
            label={t("축 방향 간격 · 기수 쪽이 +")}
            unit="m"
            value={joint.gap_m ?? 0}
            onChange={(gap_m) => update({ ...joint, gap_m })}
          />
          {joint.gap_limits_m && (
            <Limits
              unit="m"
              value={joint.gap_limits_m}
              set={(gap_limits_m) => update({ ...joint, gap_limits_m })}
            />
          )}
          {!axialOnly(part) && (
            <>
              {(["X", "Y"] as const).map((axis, i) => (
                <NumberField
                  key={axis}
                  label={t("대상 축 기준 {0}", axis)}
                  unit="m"
                  value={joint.offset_m?.[i] ?? 0}
                  onChange={(next) => {
                    const offset: [number, number] = [
                      ...(joint.offset_m ?? [0, 0]),
                    ];
                    offset[i] = next;
                    update({ ...joint, offset_m: offset });
                  }}
                />
              ))}
              <NumberField
                label={t("축 둘레 각도")}
                unit="°"
                value={joint.angle_deg ?? 0}
                onChange={(angle_deg) => update({ ...joint, angle_deg })}
              />
            </>
          )}
          {joint.angle_limits_deg && (
            <Limits
              unit="°"
              value={joint.angle_limits_deg}
              set={(angle_limits_deg) => update({ ...joint, angle_limits_deg })}
            />
          )}
          <button
            type="button"
            disabled={!pose}
            onClick={() => {
              if (!pose) return;
              // Keep the assembled pose when the joint goes away.
              w.change((old) => ({
                ...old,
                components: old.components.map((c) =>
                  c.id === part.id ? placed(part, pose) : c,
                ),
                joints: joints.filter((j) => j !== joint),
              }));
            }}
          >
            {t("현재 위치로 구속 해제")}
          </button>
          {!pose && (
            <button
              type="button"
              onClick={() =>
                w.edit(
                  ["joints"],
                  joints.filter((j) => j !== joint),
                )
              }
            >
              {t("구속만 삭제")}
            </button>
          )}
        </>
      ) : (
        <>
          <p className="muted">
            {t(
              "다른 부품을 따라가게 합니다. 현재 위치를 유지한 채 구속을 만듭니다.",
            )}
          </p>
          <label className="field">
            {t("대상 부품")}
            <select
              value={target?.id ?? ""}
              onChange={(e) => setChoice(e.target.value)}
            >
              {targets.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name || c.id}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={!report || !target || joints.length >= 64}
            onClick={() => {
              if (report && target)
                w.edit(
                  ["joints"],
                  [
                    ...joints,
                    createJoint(w.design, report, part.id, target.id),
                  ],
                );
            }}
          >
            {t("구속 추가")}
          </button>
        </>
      )}
    </fieldset>
  );
}

export function InterferenceCheck() {
  const w = useWorkspace();
  const check = useDesignImport();
  const [found, setFound] = useState<{
    design: RocketDesign;
    result: AssemblyCheck;
  } | null>(null);
  const result = found?.design === w.design ? found.result : null;
  const name = (id: string) =>
    id === "motor"
      ? t("모터")
      : w.design.components.find((c) => c.id === id)?.name || id;
  const body = (item: AssemblyBody) =>
    name(item.component_id) +
    (item.step_index == null ? "" : ` #${item.step_index}`);
  return (
    <fieldset>
      <legend>{t("간섭 검사")}</legend>
      <p className="muted">
        {t(
          "부품이 0.1 mm보다 깊게 겹치는지 확인합니다. 맞닿은 면은 간섭으로 보지 않습니다. 핀은 직사각 판으로 검사합니다.",
        )}
      </p>
      <button
        type="button"
        disabled={check.busy || w.previewState !== "ready"}
        onClick={() =>
          void check.open(
            async () =>
              (await desktopApi()).check_assembly(JSON.stringify(w.design)),
            (value) => setFound({ design: w.design, result: value }),
          )
        }
      >
        {check.busy ? t("검사 중…") : t("간섭 검사")}
      </button>
      {check.error && <p role="alert">{check.error}</p>}
      {result && (
        <div role="status">
          <p>
            {t(
              "{0} · 형체 {1}개 · {2}쌍",
              result.interferences.length
                ? t("간섭 {0}건", result.interferences.length)
                : t("간섭 없음"),
              result.bodies,
              result.pairs_checked,
            )}
          </p>
          {result.interferences.map((item) => (
            <button
              type="button"
              className="document"
              key={`${body(item.first)}|${item.first.component_id}|${body(item.second)}|${item.second.component_id}`}
              onClick={() => w.setSelection(item.second.component_id)}
            >
              {body(item.first)} ↔ {body(item.second)}
              <small>
                {t(
                  "약 {0} cm³ · z {1} mm",
                  (item.volume_m3 * 1e6).toPrecision(3),
                  item.axial_range_m
                    .map((z) => (z * 1000).toFixed(1))
                    .join("–"),
                )}
              </small>
            </button>
          ))}
          {result.skipped_components.length > 0 && (
            <p className="muted">
              {t(
                "크기가 없어 제외: {0}",
                result.skipped_components.map(name).join(", "),
              )}
            </p>
          )}
        </div>
      )}
    </fieldset>
  );
}
