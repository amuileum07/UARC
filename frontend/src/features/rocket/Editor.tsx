import { currentLanguage, t } from "../../lib/i18n";
import { desktopApi } from "../../lib/bridge";
import { addComponent, componentRemovalIssue, newId } from "../../lib/edit";
import type { ReactNode } from "react";
import { ConfigFields } from "../../components/ConfigFields";
import { NumberField } from "../../components/Fields";
import { ProjectName } from "../../components/ProjectName";
import {
  changeSurface,
  creatableKinds,
  partDefinition,
  partKind,
  parts,
  surfaceKinds,
} from "../../lib/parts";
import type { PartKind } from "../../lib/parts";
import type { ParachuteDesign, SurfaceDesign } from "../../lib/types";
import { finSectionLabels } from "../../lib/forms";
import { compatibleMaterial, densityUnits } from "../../lib/materials";
import { useWorkspace } from "../../workspace";
import { geometryGuide } from "../../lib/geometry";
import { exampleDesign, newDesign } from "../../lib/starter";
import { AssemblyEditor, FlightEditor, MotorEditor } from "./Settings";
import { OpenRocketImporter } from "./OpenRocket";
import { JointEditor } from "./Joints";
import { CadImporter, CadPlacement } from "./CadAssembly";
import { StagesEditor } from "./Stages";
import { StepRocket } from "./StepRocket";
import { MaterialsEditor, SurfaceFinishEditor } from "./Materials";

function DeleteComponent() {
  const w = useWorkspace();
  const issue = componentRemovalIssue(w.design, w.selection);
  return (
    <div>
      <button
        type="button"
        className="danger"
        disabled={!!issue}
        title={issue || t("선택한 부품을 설계에서 삭제합니다.")}
        onClick={() => w.removeComponent(w.selection)}
      >
        {t("선택 부품 삭제")}
      </button>
      {issue && <p className="muted">{issue}</p>}
    </div>
  );
}

export function Explorer() {
  const w = useWorkspace();
  const add = (kind: PartKind) => {
    const id = newId();
    const inputs = {
      id,
      name: t(parts[kind].label),
      material: newId(),
      radius: w.preview?.result.simulation?.rocket.radius || 0.025,
    };
    w.change((old) => addComponent(old, kind, inputs, t("사용자 재질")));
    w.setSelection(id);
  };
  return (
    <div className="panel scroll">
      <p className="eyebrow">ROCKET DESIGN</p>
      <h2>
        <ProjectName />
      </h2>
      <div className="file-actions">
        <button
          type="button"
          onClick={() =>
            void w.act(async () => w.replace(await newDesign(), true))
          }
        >
          {t("새 설계")}
        </button>
        <button
          type="button"
          onClick={() =>
            void w.act(async () => w.replace(await exampleDesign(), true))
          }
        >
          {t("예제 로켓 열기")}
        </button>
        <button
          type="button"
          onClick={() =>
            void w.act(async () => {
              const design = await (await desktopApi()).import_design_file();
              if (design) w.replace(design);
            })
          }
        >
          {t("설계 파일 열기")}
        </button>
        <button
          type="button"
          disabled={
            !["ready", "empty"].includes(w.previewState) ||
            Object.keys(w.problems).some((key) => key.startsWith("field:"))
          }
          onClick={() =>
            void w.act(async () => {
              await (
                await desktopApi()
              ).export_design_file(JSON.stringify(w.design));
            })
          }
        >
          {t("설계 파일 내보내기")}
        </button>
      </div>
      <h3>{t("로켓 부품")}</h3>
      <fieldset className="tree" aria-label={t("로켓 부품")}>
        <button
          type="button"
          className={w.selection === "assembly" ? "selected" : ""}
          onClick={() => w.setSelection("assembly")}
        >
          {t("로켓 전체 · 항력 · 실측값")}
        </button>
        {w.design.components.map((component) => {
          const stIdx = w.design.stages?.findIndex(
            (s) => s.id === component.stage_id,
          );
          const badge =
            stIdx != null && stIdx >= 0 ? ` [${t("{0}단", stIdx + 1)}]` : "";
          return (
            <button
              type="button"
              key={component.id}
              className={w.selection === component.id ? "selected" : ""}
              onClick={() => w.setSelection(component.id)}
            >
              <span aria-hidden="true">◇</span>{" "}
              {(component.name || component.id) + badge}
            </button>
          );
        })}
      </fieldset>
      {w.design.components.some((c) => c.id === w.selection) && (
        <DeleteComponent />
      )}
      <h3>{t("비행 준비")}</h3>
      <fieldset className="tree" aria-label={t("비행 준비")}>
        <button
          type="button"
          className={w.selection === "stages" ? "selected" : ""}
          onClick={() => w.setSelection("stages")}
        >
          {t("⇶ 다단 · 분리 · 연결줄")}
        </button>
        <button
          type="button"
          className={w.selection === "motor" ? "selected" : ""}
          onClick={() => w.setSelection("motor")}
        >
          {t("◈ 모터 · 추진제")}
        </button>
        <button
          type="button"
          className={w.selection === "flight" ? "selected" : ""}
          onClick={() => w.setSelection("flight")}
        >
          {t("↗ 비행 설정")}
        </button>
        <button
          type="button"
          className={w.selection === "materials" ? "selected" : ""}
          onClick={() => w.setSelection("materials")}
        >
          {t("▦ 재질")}
        </button>
      </fieldset>
      <h3>{t("부품 추가")}</h3>
      <div className="button-row">
        {creatableKinds.map((kind) => (
          <button
            type="button"
            key={kind}
            disabled={w.design.components.length >= 64}
            onClick={() => add(kind)}
          >
            {t(parts[kind].label)}
          </button>
        ))}
      </div>
      <h3>{t("파일에서 가져오기")}</h3>
      <StepRocket />
      <CadImporter />
      <OpenRocketImporter />
      <h3>{t("저장한 설계")}</h3>
      {w.saved.length === 0 && (
        <p className="muted">{t("저장하면 여기에 표시됩니다.")}</p>
      )}
      {w.saved.map((item) => (
        <button
          type="button"
          className="document"
          key={item.design_id}
          onClick={() =>
            void w.act(async () =>
              w.replace(
                await (await desktopApi()).get_saved_design(item.design_id),
                true,
              ),
            )
          }
        >
          {item.name}
          <small>
            {new Date(item.created_at).toLocaleString(currentLanguage())}
          </small>
        </button>
      ))}
    </div>
  );
}
function FinSection({ part, path }: { part: SurfaceDesign; path: string[] }) {
  const w = useWorkspace();
  const profile = part.fin_profile;
  return (
    <fieldset>
      <legend>{t("핀 단면")}</legend>
      <label className="field">
        {t("형상")}
        <select
          value={part.fin_section ?? "square"}
          onChange={(event) =>
            w.edit(
              [...path, "fin_section"],
              event.target.value === "square" ? null : event.target.value,
            )
          }
        >
          {Object.entries(finSectionLabels).map(([key, label]) => (
            <option key={key} value={key}>
              {t(label)}
            </option>
          ))}
        </select>
      </label>
      {profile ? (
        <>
          <p className="muted">
            {t(
              "STEP에서 측정한 단면으로 질량을 계산합니다. 측정점 {0}개 · 끝단/뿌리 두께 비 {1}. 두께는 스팬 중앙의 최댓값입니다. 형상을 바꾸면 측정 단면이 지워집니다.",
              profile.stations.length,
              Number((profile.tip_ratio ?? 1).toFixed(3)),
            )}
          </p>
          <button
            type="button"
            onClick={() => w.edit([...path, "fin_profile"], null)}
          >
            {t("측정 단면 지우고 평판 질량 사용")}
          </button>
        </>
      ) : (
        <p className="muted">
          {t("측정 단면이 없으면 질량은 일정한 두께의 평판으로 계산합니다.")}
        </p>
      )}
    </fieldset>
  );
}
function ParachuteFabric({
  part,
  path,
}: {
  part: ParachuteDesign;
  path: string[];
}) {
  const w = useWorkspace();
  return (
    <fieldset>
      <legend>{t("낙하산 원단 · 줄")}</legend>
      <p className="muted">
        {t(
          "원단의 면밀도(kg/m²)는 원단 면적과 곱하며 두께는 사용하지 않습니다. 줄은 수동 질량 또는 선밀도 × 전체 길이로 계산합니다.",
        )}
      </p>
      <label className="field">
        {t("줄 재질")}
        <select
          value={part.line_material || ""}
          onChange={(event) =>
            w.edit(path, {
              ...part,
              line_material: event.target.value || null,
              line_length: event.target.value
                ? part.line_length || 1
                : part.line_length,
            })
          }
        >
          <option value="">{t("수동 줄 질량")}</option>
          {Object.entries(w.design.materials || {})
            .filter(([, entry]) => entry.density_type === "line")
            .map(([id, entry]) => (
              <option key={id} value={id}>
                {entry.name} · {entry.density} kg/m
              </option>
            ))}
        </select>
      </label>
      {part.line_material ? (
        <NumberField
          label={t("줄 전체 길이 · 모든 줄의 합")}
          unit="m"
          value={part.line_length || 0}
          onChange={(number) => w.edit([...path, "line_length"], number)}
        />
      ) : (
        <NumberField
          label={t("줄 질량")}
          unit="kg"
          value={part.line_mass || 0}
          onChange={(number) => w.edit([...path, "line_mass"], number)}
        />
      )}
    </fieldset>
  );
}
export function Properties() {
  const w = useWorkspace();
  const guideField = (target: EventTarget) => {
    const path =
      target instanceof HTMLInputElement &&
      !target.readOnly &&
      ["decimal", "numeric"].includes(target.inputMode)
        ? target.closest<HTMLElement>("[data-field]")?.dataset.field?.split(".")
        : null;
    w.setGeometryField(path && geometryGuide(w.design, path) ? path : null);
  };
  const index = w.design.components.findIndex((c) => c.id === w.selection);
  const component = w.design.components[index];
  let content: ReactNode;
  if (w.selection === "materials") content = <MaterialsEditor />;
  else if (w.selection === "stages") content = <StagesEditor />;
  else if (w.selection === "flight") content = <FlightEditor />;
  else if (w.selection === "motor") content = <MotorEditor />;
  else if (w.selection === "assembly") content = <AssemblyEditor />;
  else if (!component) content = <p>{t("부품을 선택하세요.")}</p>;
  else {
    const base = ["components", String(index)];
    const kind = partKind(component);
    const definition = partDefinition(component);
    content = (
      <>
        <p className="eyebrow">COMPONENT PROPERTIES</p>
        <h2>{component.name || component.id}</h2>
        <DeleteComponent />
        {w.design.stages && w.design.stages.length >= 2 && (
          <label className="field">
            {t("소속 단")}
            <select
              value={component.stage_id ?? w.design.stages[0].id}
              disabled={
                definition.airframe &&
                !w.design.components.some(
                  (c) =>
                    c.id !== component.id &&
                    c.stage_id === component.stage_id &&
                    partDefinition(c).airframe,
                )
              }
              onChange={(event) =>
                w.edit([...base, "stage_id"], event.target.value)
              }
            >
              {w.design.stages.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {"material" in component && (
          <label className="field">
            {t("재질")}
            <select
              value={component.material}
              onChange={(event) =>
                w.edit([...base, "material"], event.target.value)
              }
            >
              {Object.entries(w.design.materials || {}).map(
                ([id, material]) =>
                  compatibleMaterial(material, kind) && (
                    <option key={id} value={id}>
                      {material.name} ·{" "}
                      {densityUnits[material.density_type || "bulk"]}
                    </option>
                  ),
              )}
            </select>
          </label>
        )}
        {"material" in component && (
          <button type="button" onClick={() => w.setSelection("materials")}>
            {t("재질 라이브러리 열기")}
          </button>
        )}
        {"surface" in component && (
          <label className="field">
            {t("공력면 종류")}
            <select
              value={kind}
              onChange={(event) => {
                const next = surfaceKinds.find(
                  (item) => item === event.target.value,
                );
                if (next)
                  w.edit([...base, "surface"], changeSurface(component, next));
              }}
            >
              {surfaceKinds.map((item) => (
                <option key={item} value={item}>
                  {t(parts[item].label)}
                </option>
              ))}
            </select>
          </label>
        )}
        <ConfigFields
          key={`fields:${component.id}`}
          object={component}
          schemaName={definition.schema}
          path={base}
          omit={[
            "material",
            "solid",
            "other_solids",
            "rotation_deg",
            "surface_finish",
            "line_material",
            "fin_section",
            "fin_profile",
            // A joint computes these; its editor shows the result.
            ...(w.design.joints?.some((j) => j.component_id === component.id)
              ? ["position", "offset_m"]
              : []),
            ...(definition.omit ?? []),
            ...(component.component_type === "parachute" &&
            w.design.materials?.[component.material]?.density_type === "surface"
              ? ["thickness"]
              : []),
          ]}
        />
        {component.component_type === "surface" &&
          component.surface.surface_type === "trapezoidal_fins" && (
            <FinSection part={component} path={base} />
          )}
        <JointEditor key={`joint:${component.id}`} part={component} />
        {component.component_type === "cad" && (
          <CadPlacement key={component.id} part={component} path={base} />
        )}
        {definition.airframe && (
          <SurfaceFinishEditor
            key={`finish:${component.id}`}
            value={
              "surface_finish" in component ? component.surface_finish : null
            }
            path={[...base, "surface_finish"]}
          />
        )}
        {component.component_type === "parachute" && (
          <ParachuteFabric part={component} path={base} />
        )}
        <p className="muted">
          {t(
            "위치 기준: 동체 뒤끝 / 노즈 끝 / 트랜지션 앞끝 / 핀 루트 앞전 / 수납 부품 CG / CAD 부피 중심. 단위 m. 실측 관성은 부품 자체 CG 기준입니다.",
          )}
        </p>
      </>
    );
  }
  return (
    <div
      className="panel scroll"
      onFocusCapture={(event) => guideField(event.target)}
      onClickCapture={(event) => {
        if (event.target instanceof HTMLInputElement) guideField(event.target);
      }}
    >
      {content}
    </div>
  );
}
