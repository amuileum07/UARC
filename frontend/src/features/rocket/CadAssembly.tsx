import { useState } from "react";
import { NumberField } from "../../components/Fields";
import { alignedPosition } from "../../lib/assembly";
import type { Anchor } from "../../lib/assembly";
import { desktopApi } from "../../lib/bridge";
import type { CadPartDesign, CadSolid } from "../../lib/types";
import { useWorkspace } from "../../workspace";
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
      <summary>CAD 질량 부품 추가 · STL / STEP</summary>
      <p className="muted">
        공력면을 유지하고 질량과 관성만 추가합니다. 부품당 삼각형은 최대
        20,000개입니다.
      </p>
      <label className="field">
        형식
        <select
          value={step ? "step" : "stl"}
          onChange={(e) => setStep(e.target.value === "step")}
        >
          <option value="stl">STL · 단일 솔리드</option>
          <option value="step">STEP · 개별 또는 전체</option>
        </select>
      </label>
      {step ? (
        <>
          <NumberField
            label="솔리드 번호"
            value={bodyIndex}
            onChange={setBodyIndex}
            integer
          />
          <p className="muted">
            0은 원래 배치를 유지한 전체 묶음, 1부터는 개별 솔리드입니다.
            변환에는 Python 버전과 Open CASCADE가 필요합니다.
          </p>
        </>
      ) : (
        <label className="field">
          STL 단위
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
        재질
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
          체적 밀도 재질 추가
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
                  throw new Error("0~128 사이의 솔리드 번호를 선택하세요.");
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
              edit(["components"], [...design.components, part]);
              setSelection(part.id);
            },
          )
        }
      >
        {file.busy ? "읽는 중…" : step ? "STEP 파일 선택" : "STL 파일 선택"}
      </button>
      {file.error && <p role="alert">{file.error}</p>}
    </details>
  );
}

function StationChoice({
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
        <option value="aft">꼬리 쪽 끝</option>
        <option value="center">무게중심</option>
        <option value="fore">기수 쪽 끝</option>
      </select>
    </label>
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
  const angles = part.rotation_deg ?? [0, 0, 0];
  const bodies = [part.solid, ...(part.other_solids ?? [])];
  const faceCount = bodies.reduce((n, s) => n + s.faces.length, 0);
  const volume = bodies.reduce((v, s) => v + (s.step_volume_m3 ?? 0), 0);
  return (
    <fieldset>
      <legend>CAD 부품 조립</legend>
      <p className="muted" title={part.solid.sha256}>
        {part.solid.filename} · {part.solid.source_unit} · 솔리드{" "}
        {bodies.length}개 · 삼각형 {faceCount.toLocaleString()}개
      </p>
      {ready && self?.cad_volume_m3 && (
        <p>
          부피 {(self.cad_volume_m3 * 1e6).toPrecision(5)} cm³ · 질량{" "}
          {(self.mass_kg * 1e3).toPrecision(5)} g
        </p>
      )}
      {ready && self?.cad_volume_m3 && volume > 0 && (
        <p className="muted">
          STEP 원본과 삼각형 모델의 부피 차이{" "}
          {((self.cad_volume_m3 / volume - 1) * 100).toFixed(3)}%
        </p>
      )}
      <p className="muted">
        위치는 기체 축 위 부품의 무게중심입니다. 3D에서 이동·회전 손잡이를
        사용할 수 있습니다. 외부 돌출물의 항력은 전체 로켓 설정에 추가하세요.
      </p>
      {angles.map((value, index) => (
        <NumberField
          key={"XYZ"[index]}
          label={`${"XYZ"[index]}축 회전`}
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
        회전 초기화
      </button>
      <StationChoice label="이 부품 기준점" anchor={own} set={setOwn} />
      <label className="field">
        정렬 대상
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
      <StationChoice label="대상 기준점" anchor={anchor} set={setAnchor} />
      <button
        type="button"
        disabled={!ready || !self || !target}
        onClick={() => {
          if (self && target)
            w.edit(
              [...path, "position"],
              alignedPosition(self, own, target, anchor),
            );
        }}
      >
        축 방향으로 정렬
      </button>
    </fieldset>
  );
}
