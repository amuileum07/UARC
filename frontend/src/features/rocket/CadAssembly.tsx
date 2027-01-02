import { t } from "../../lib/i18n";
import { useState } from "react";
import { NumberField } from "../../components/Fields";
import { alignedPosition } from "../../lib/assembly";
import type { Anchor } from "../../lib/assembly";
import { desktopApi } from "../../lib/bridge";
import type { CadPartDesign, CadSolid } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { InstallProgress } from "./InstallProgress";
import { StationChoice } from "./Joints";
import { useDesignImport } from "./useDesignImport";

export function CadImporter() {
  const { design, edit, setSelection } = useWorkspace();
  const [unit, setUnit] = useState<CadSolid["source_unit"]>("mm");
  const [choice, setChoice] = useState("");
  const [step, setStep] = useState(false);
  const [bodyIndex, setBodyIndex] = useState(0);
  const file = useDesignImport();
  const materials = Object.entries(design.materials ?? {}).filter(
    ([, m]) => (m.density_type ?? "bulk") === "bulk",
  );
  const material =
    materials.find(([k]) => k === choice)?.[0] ?? materials[0]?.[0] ?? "";
  return (
    <details className="library-panel">
      <summary>{t("CAD 질량 부품 추가 · STL / STEP")}</summary>
      <p className="muted">
        {t(
          "공력면을 유지하고 질량과 관성만 추가합니다. 부품당 삼각형은 최대 20,000개입니다.",
        )}
      </p>
      <label className="field">
        {t("형식")}
        <select
          value={step ? "step" : "stl"}
          onChange={(e) => setStep(e.target.value === "step")}
        >
          <option value="stl">{t("STL · 단일 솔리드")}</option>
          <option value="step">{t("STEP · 개별 또는 전체")}</option>
        </select>
      </label>
      {step ? (
        <>
          <NumberField
            label={t("솔리드 번호")}
            value={bodyIndex}
            onChange={setBodyIndex}
            integer
          />
          <p className="muted">
            {t("0은 원래 배치를 유지한 전체 묶음, 1부터는 개별 솔리드입니다.")}{" "}
            {t(
              "STEP 변환기가 없으면 처음 한 번 Open CASCADE(50~70 MB)를 자동으로 내려받아 앱 데이터 폴더에 설치합니다.",
            )}
          </p>
        </>
      ) : (
        <label className="field">
          {t("STL 단위")}
          <select
            value={unit}
            onChange={(e) => setUnit(e.target.value as CadSolid["source_unit"])}
          >
            {["mm", "cm", "m", "in"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      )}
      <label className="field">
        {t("재질")}
        <select value={material} onChange={(e) => setChoice(e.target.value)}>
          {materials.map(([key, m]) => (
            <option key={key} value={key}>
              {m.name} · {m.density} kg/m³
            </option>
          ))}
        </select>
      </label>
      {!material && (
        <button type="button" onClick={() => setSelection("materials")}>
          {t("체적 밀도 재질 추가")}
        </button>
      )}
      <button
        type="button"
        disabled={file.busy || !material || design.components.length >= 64}
        onClick={() =>
          void file.open(
            async () => {
              const api = await desktopApi();
              if (step) {
                if (
                  !Number.isInteger(bodyIndex) ||
                  bodyIndex < 0 ||
                  bodyIndex > 128
                )
                  throw new Error(t("0~128 사이의 솔리드 번호를 선택하세요."));
                return api.import_step_part(
                  JSON.stringify(design),
                  material,
                  bodyIndex,
                );
              }
              return api.import_cad_part(
                JSON.stringify(design),
                unit,
                material,
              );
            },
            (part) => {
              const stageId = design.stages?.at(-1)?.id;
              edit(
                ["components"],
                [
                  ...design.components,
                  stageId ? { ...part, stage_id: stageId } : part,
                ],
              );
              setSelection(part.id);
            },
          )
        }
      >
        {file.busy
          ? t("읽는 중…")
          : step
            ? t("STEP 파일 선택")
            : t("STL 파일 선택")}
      </button>
      {step && <InstallProgress busy={file.busy} />}
      {file.error && <p role="alert">{file.error}</p>}
    </details>
  );
}

export function CadPlacement({
  part,
  path,
}: {
  part: CadPartDesign;
  path: string[];
}) {
  const w = useWorkspace();
  const [targetId, setTarget] = useState("");
  const [own, setOwn] = useState<Anchor>("center");
  const [anchor, setAnchor] = useState<Anchor>("center");
  const ready = w.previewState === "ready" && w.preview?.design === w.design;
  const report = w.preview?.result.mass_properties.components ?? [];
  const self = report.find((c) => c.id === part.id);
  const candidates = report.filter((c) => c.id !== part.id);
  const target = candidates.find((c) => c.id === targetId) ?? candidates[0];
  const driven = !!w.design.joints?.some((j) => j.component_id === part.id);
  const angles = part.rotation_deg ?? [0, 0, 0];
  const bodies = [part.solid, ...(part.other_solids ?? [])];
  const faceCount = bodies.reduce((n, s) => n + s.faces.length, 0);
  const volume = bodies.reduce((v, s) => v + (s.step_volume_m3 ?? 0), 0);
  return (
    <fieldset>
      <legend>{t("CAD 부품 조립")}</legend>
      <p className="muted" title={part.solid.sha256}>
        {t(
          "{0} · {1} · 솔리드 {2}개 · 삼각형 {3}개",
          part.solid.filename,
          part.solid.source_unit,
          bodies.length,
          faceCount.toLocaleString(),
        )}
      </p>
      {ready && self?.cad_volume_m3 && (
        <p>
          {t(
            "부피 {0} cm³ · 질량 {1} g",
            (self.cad_volume_m3 * 1e6).toPrecision(5),
            (self.mass_kg * 1e3).toPrecision(5),
          )}
        </p>
      )}
      {ready && self?.cad_volume_m3 && volume > 0 && (
        <p className="muted">
          {t(
            "STEP 원본과 삼각형 모델의 부피 차이 {0}%",
            ((self.cad_volume_m3 / volume - 1) * 100).toFixed(3),
          )}
        </p>
      )}
      <p className="muted">
        {t(
          "위치와 축 외 위치는 부피 중심 기준입니다. 솔리드별 재질을 바꾸면 무게중심만 이동하고 형상은 그대로입니다. 3D에서 이동·회전 손잡이를 사용할 수 있습니다. 외부 돌출물의 항력은 전체 로켓 설정에 추가하세요.",
        )}
      </p>
      {bodies.length > 1 && (
        <details>
          <summary>{t("솔리드별 재질 · {0}개", bodies.length)}</summary>
          {bodies.map((body, index) => (
            <label
              className="field"
              key={body.step_index ?? `${body.sha256}:${index}`}
            >
              {t("솔리드 #{0}", body.step_index ?? index + 1)}
              <select
                value={body.material ?? ""}
                onChange={(e) =>
                  w.edit(
                    [
                      ...path,
                      ...(index
                        ? ["other_solids", String(index - 1)]
                        : ["solid"]),
                      "material",
                    ],
                    e.target.value || null,
                  )
                }
              >
                <option value="">
                  {t(
                    "부품 재질 · {0}",
                    w.design.materials?.[part.material]?.name,
                  )}
                </option>
                {Object.entries(w.design.materials ?? {})
                  .filter(([, m]) => (m.density_type ?? "bulk") === "bulk")
                  .map(([id, m]) => (
                    <option key={id} value={id}>
                      {m.name} · {m.density} kg/m³
                    </option>
                  ))}
              </select>
            </label>
          ))}
        </details>
      )}
      {angles.map((value, index) => (
        <NumberField
          key={"XYZ"[index]}
          label={t("{0}축 회전", "XYZ"[index])}
          unit="°"
          value={value}
          onChange={(next) =>
            w.edit(
              [...path, "rotation_deg"],
              angles.map((a, i) => (i === index ? next : a)),
            )
          }
        />
      ))}
      <button
        type="button"
        onClick={() => w.edit([...path, "rotation_deg"], [0, 0, 0])}
      >
        {t("회전 초기화")}
      </button>
      <StationChoice label={t("이 부품 기준점")} anchor={own} set={setOwn} />
      <label className="field">
        {t("정렬 대상")}
        <select
          value={target?.id ?? ""}
          onChange={(e) => setTarget(e.target.value)}
        >
          {candidates.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name || c.id}
            </option>
          ))}
        </select>
      </label>
      <StationChoice label={t("대상 기준점")} anchor={anchor} set={setAnchor} />
      <button
        type="button"
        disabled={!ready || !self || !target || driven}
        onClick={() => {
          if (self && target)
            w.edit(
              [...path, "position"],
              alignedPosition(part.position, self, own, target, anchor),
            );
        }}
      >
        {t("축 방향으로 정렬")}
      </button>
    </fieldset>
  );
}
