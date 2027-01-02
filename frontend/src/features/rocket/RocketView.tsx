import { t, useLanguage } from "../../lib/i18n";
import { lazy, Suspense, useId, useMemo, useState } from "react";
import {
  finVertices,
  geometryGuide,
  partColor,
  previewParts,
} from "../../lib/geometry";
import type { PreviewPart } from "../../lib/geometry";
import { applyPoses } from "../../lib/assembly";
import { cadOutlines } from "../../lib/cadOutline";
import { hasAirframe } from "../../lib/edit";
import { partDefinition } from "../../lib/parts";
import type { DesignReport, RocketDesign } from "../../lib/types";
import {
  marginText,
  stabilityIssue,
  stabilityLabels,
} from "../../lib/stability";
import { exampleDesign } from "../../lib/starter";
import { useWorkspace } from "../../workspace";

const Rocket3D = lazy(() =>
  import("./Rocket3D").then((module) => ({ default: module.Rocket3D })),
);

interface Outline {
  id: string;
  part: PreviewPart;
  /** Closed side view as [z, x] in rocket axes, m. */
  points: number[][];
}

function sideOutlines(
  design: RocketDesign,
  report: DesignReport,
  parts: PreviewPart[],
): Outline[] {
  return parts.flatMap((part) => {
    const component = design.components.find((c) => c.id === part.id);
    const properties = report.components.find((c) => c.id === part.id);
    if (component?.component_type === "cad" && properties?.cad_centroid_m)
      return cadOutlines(component, properties.cad_centroid_m).map(
        (points, i) => ({ id: `${part.id}-solid-${i}`, part, points }),
      );
    if (part.type === "fin")
      return Array.from({ length: part.count }, (_, i) => ({
        id: `${part.id}-fin-${i}`,
        part,
        points: finVertices(part, properties?.fin_outline_m ?? [], i).map(
          ([x, y]) => [y, x],
        ),
      }));
    const mirrored = part.profile.map(([z, r]) => [z, -r]).reverse();
    return [
      {
        id: part.id,
        part,
        points: [...part.profile, ...mirrored].map(([z, r]) => [
          z,
          r + part.offset[0],
        ]),
      },
    ];
  });
}

export function RocketView() {
  const w = useWorkspace();
  const [mode, setMode] = useState<"2D" | "3D">("2D");
  const [interior, setInterior] = useState(false);
  const [tool, setTool] = useState<"orbit" | "translate" | "rotate">("orbit");
  const index = w.design.components.findIndex((c) => c.id === w.selection);
  const selected = w.design.components[index];
  const cad = selected?.component_type === "cad" ? selected : null;
  const drawing = selected && partDefinition(selected).drawing;
  const airframe = hasAirframe(w.design);
  // A hidden part must appear when it is selected or is all there is to see.
  const mustShow =
    (!airframe && w.design.components.length > 0) ||
    drawing === "internal" ||
    drawing === "cad";
  const showInternals = interior || mustShow;
  const [error, setError] = useState("");
  const [fit, setFit] = useState(0);
  const preview = w.preview;
  const shown = useMemo(
    () => preview && applyPoses(preview.design, preview.result.mass_properties),
    [preview],
  );
  const driven = !!w.design.joints?.some(
    (joint) => joint.component_id === w.selection,
  );
  const stability = preview?.result.stability;
  const cp = stability?.center_of_pressure_m;
  const issue = stabilityIssue(preview?.result);
  const language = useLanguage();
  // biome-ignore lint/correctness/useExhaustiveDependencies: the guide text is translated, so it must be rebuilt for a new language.
  const guide = useMemo(() => {
    if (!preview || !shown) return null;
    const current = geometryGuide(
      shown,
      w.geometryField,
      preview.result.mass_properties,
    );
    return current?.componentId && current.componentId !== w.selection
      ? null
      : current;
  }, [preview, shown, w.geometryField, w.selection, language]);
  const marker = useId().replaceAll(":", "");
  const { parts, outlines } = useMemo(() => {
    if (!preview || !shown) return { parts: [], outlines: [] };
    const report = preview.result.mass_properties;
    const parts = previewParts(shown, report);
    return { parts, outlines: sideOutlines(shown, report, parts) };
  }, [preview, shown]);
  // Later shapes cover earlier ones and take the click: internals go on top of a
  // see-through body, and CAD goes behind a solid one.
  const behind = showInternals ? "body" : "cad";
  const drawn = outlines
    .filter(({ part }) => showInternals || part.type !== "internal")
    .sort(
      (a, b) => Number(b.part.type === behind) - Number(a.part.type === behind),
    );
  const lateral = preview?.result.mass_properties.effective
    .center_of_mass_lateral_m ?? [0, 0];
  const guidePoints = guide ? [guide.origin, guide.from, guide.to] : [];
  const positions = [
    ...parts.flatMap((part) => part.profile.map(([z]) => z)),
    ...guidePoints.map((point) => point[1]),
  ];
  const low = positions.length ? Math.min(...positions) : 0,
    high = positions.length ? Math.max(...positions) : 1;
  const length = Math.max(high - low, 1e-3);
  const radius = Math.max(
    length * 0.08,
    guide ? length * 0.08 : 0,
    ...parts.flatMap((part) =>
      part.profile.map(([, r]) => Math.abs(r) + Math.abs(part.offset[0])),
    ),
    ...guidePoints.map((point) => Math.abs(point[0])),
  );
  // Text and lines follow the visible size, also for a part wider than it is long.
  const scale = Math.max(length, radius * 4.5);
  return (
    <section className="view-panel">
      <div className="panel-toolbar">
        <fieldset className="segmented" aria-label={t("로켓 보기")}>
          {(["2D", "3D"] as const).map((view) => (
            <button
              type="button"
              key={view}
              aria-pressed={mode === view}
              onClick={() => {
                setError("");
                setMode(view);
              }}
            >
              {view}
            </button>
          ))}
        </fieldset>
        <label
          title={
            mustShow
              ? t("선택한 부품이 보이도록 내부를 함께 표시합니다.")
              : undefined
          }
        >
          <input
            type="checkbox"
            checked={showInternals}
            disabled={mustShow}
            onChange={(e) => setInterior(e.target.checked)}
          />{" "}
          {t("내부 표시")}
        </label>
        {mode === "3D" && preview && (
          <button type="button" onClick={() => setFit((count) => count + 1)}>
            {t("화면 맞춤")}
          </button>
        )}
        {mode === "3D" && cad && !driven && (
          <fieldset className="segmented" aria-label={t("CAD 조립 도구")}>
            {(["orbit", "translate", "rotate"] as const).map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={key === tool}
                onClick={() => setTool(key)}
              >
                {
                  { orbit: t("보기"), translate: t("이동"), rotate: t("회전") }[
                    key
                  ]
                }
              </button>
            ))}
          </fieldset>
        )}
        <span className="muted" role="status">
          {w.previewState === "ready"
            ? t("최신 설계")
            : w.previewState === "empty"
              ? t("부품 없음")
              : w.previewState === "pending"
                ? t("계산 중 · 이전 형상")
                : t("입력 확인 · 이전 형상")}
        </span>
      </div>
      {error && <p className="notice">{error}</p>}
      {preview && !airframe && w.design.components.length > 0 && (
        <p className="notice" role="status">
          {cad || parts.some((part) => part.type === "cad")
            ? t(
                "CAD 부품은 형상·질량·관성만 계산합니다. 비행하려면 부품 추가에서 동체·노즈를 더하거나, 기체 전체 파일이면 전체 로켓 STEP 가져오기를 사용하세요.",
              )
            : t("비행하려면 부품 추가에서 동체나 노즈를 더하세요.")}
        </p>
      )}
      {preview && shown ? (
        <>
          <div className="viewport">
            {mode === "3D" ? (
              <Suspense
                fallback={
                  <p className="empty">{t("3D 엔진을 불러오는 중…")}</p>
                }
              >
                <Rocket3D
                  design={shown}
                  report={preview.result.mass_properties}
                  interior={showInternals}
                  fit={fit}
                  tool={
                    cad &&
                    !driven &&
                    w.previewState === "ready" &&
                    preview.design === w.design
                      ? tool
                      : "orbit"
                  }
                  commit={(id, change) => {
                    if (cad?.id === id && preview.design === w.design)
                      w.edit(["components", String(index)], {
                        ...cad,
                        ...change,
                      });
                  }}
                  selection={w.selection}
                  select={w.setSelection}
                  guide={guide}
                  fallback={(message) => {
                    setError(message);
                    setMode("2D");
                  }}
                />
              </Suspense>
            ) : (
              <svg
                className="rocket-svg"
                viewBox={`${low - length * 0.08} ${-radius * (guide ? 2.1 : 1.7)} ${length * (guide ? 1.3 : 1.16)} ${radius * (guide ? 4.2 : 3.4)}`}
                aria-label={t("로켓 2D 측면도")}
              >
                <line
                  x1={low - length * 0.04}
                  x2={high + length * 0.04}
                  y1="0"
                  y2="0"
                  stroke="#bcbcbc"
                  strokeWidth={scale / 1000}
                  strokeDasharray={`${scale / 100} ${scale / 100}`}
                />
                {drawn.map(({ id, part, points }) => (
                  // biome-ignore lint/a11y/useSemanticElements: SVG polygons cannot be HTML buttons; keyboard activation and the component tree both support selection.
                  <polygon
                    key={id}
                    role="button"
                    tabIndex={0}
                    aria-label={part.name}
                    aria-pressed={part.id === w.selection}
                    points={points.map(([z, r]) => `${z},${-r}`).join(" ")}
                    fill={partColor(part.type, part.id === w.selection)}
                    fillOpacity={
                      showInternals && part.type === "body" ? 0.25 : 0.85
                    }
                    stroke={part.id === w.selection ? "#111111" : "#555555"}
                    strokeWidth={scale / 700}
                    onClick={() => w.setSelection(part.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        w.setSelection(part.id);
                      }
                    }}
                  >
                    <title>{part.name}</title>
                  </polygon>
                ))}
                <circle
                  cx={preview.result.mass_properties.effective.center_of_mass_m}
                  cy={-lateral[0]}
                  r={scale / 150}
                  fill="#666666"
                />
                <text
                  x={preview.result.mass_properties.effective.center_of_mass_m}
                  y={radius * 1.5}
                  textAnchor="middle"
                  fontSize={scale / 45}
                  fill="#333333"
                >
                  {t("CG · 기체만")}
                </text>
                {stability?.includes_motor && !guide && (
                  <g aria-label={t("점화 시 무게중심")} pointerEvents="none">
                    <circle
                      cx={stability.ignition.center_of_mass_m}
                      cy={0}
                      r={scale / 128}
                      fill="#b65400"
                    />
                    <text
                      x={stability.ignition.center_of_mass_m}
                      y={radius * 1.5 - scale / 35}
                      textAnchor="middle"
                      fontSize={scale / 45}
                      fill="#b65400"
                    >
                      {t("CG · 점화 시")}
                    </text>
                  </g>
                )}
                {cp != null && !guide && (
                  <g
                    aria-label={t("압력중심 · Mach {0}", stability?.mach)}
                    pointerEvents="none"
                    fill="#006b68"
                  >
                    <line
                      x1={cp}
                      x2={cp}
                      y1={-radius * 1.15}
                      y2={0}
                      stroke="#006b68"
                      strokeWidth={scale / 600}
                    />
                    <circle cx={cp} cy={0} r={scale / 128} />
                    <text
                      x={cp}
                      y={-radius * 1.28}
                      textAnchor="middle"
                      fontSize={scale / 45}
                    >
                      CP · M {stability?.mach}
                    </text>
                  </g>
                )}
                {guide && (
                  <g
                    className="geometry-axes"
                    aria-label={t("좌표와 치수 안내")}
                    pointerEvents="none"
                    data-guide-field={guide.field}
                  >
                    <defs>
                      {["#2464a6", "#137354", "#b65400"].map((color, index) => (
                        <marker
                          key={color}
                          id={`${marker}-${index}`}
                          viewBox="0 0 10 10"
                          refX="8"
                          refY="5"
                          markerWidth="6"
                          markerHeight="6"
                          orient="auto-start-reverse"
                        >
                          <path d="M 0 0 L 10 5 L 0 10 z" fill={color} />
                        </marker>
                      ))}
                    </defs>
                    <line
                      x1={guide.origin[1]}
                      y1={-guide.origin[0]}
                      x2={guide.origin[1] + length * 0.12}
                      y2={-guide.origin[0]}
                      stroke="#2464a6"
                      markerEnd={`url(#${marker}-0)`}
                    />
                    <text
                      x={guide.origin[1] + length * 0.13}
                      y={-guide.origin[0]}
                      fontSize={scale / 60}
                      fill="#2464a6"
                    >
                      +z
                    </text>
                    <line
                      x1={guide.origin[1]}
                      y1={-guide.origin[0]}
                      x2={guide.origin[1]}
                      y2={-guide.origin[0] - radius * 0.8}
                      stroke="#137354"
                      markerEnd={`url(#${marker}-1)`}
                    />
                    <text
                      x={guide.origin[1]}
                      y={-guide.origin[0] - radius * 0.9}
                      fontSize={scale / 60}
                      fill="#137354"
                    >
                      +r
                    </text>
                    <line
                      x1={guide.from[1]}
                      y1={-guide.from[0]}
                      x2={guide.to[1]}
                      y2={-guide.to[0]}
                      stroke="#b65400"
                      markerStart={`url(#${marker}-2)`}
                      markerEnd={`url(#${marker}-2)`}
                    />
                    <circle
                      cx={guide.origin[1]}
                      cy={-guide.origin[0]}
                      r={scale / 180}
                      fill="#ffffff"
                      stroke="#b65400"
                    />
                    {Object.entries({ from: guide.from, to: guide.to }).map(
                      ([end, point]) => (
                        <circle
                          key={end}
                          cx={point[1]}
                          cy={-point[0]}
                          r={scale / 220}
                          fill="#b65400"
                        />
                      ),
                    )}
                  </g>
                )}
              </svg>
            )}
            {guide && (
              <div
                className="geometry-guide"
                role="status"
                aria-live="polite"
                data-guide-field={guide.field}
              >
                <button
                  type="button"
                  aria-label={t("좌표 안내 닫기")}
                  title="Esc"
                  onClick={() => w.setGeometryField(null)}
                >
                  ×
                </button>
                <strong>
                  {guide.label} · {Number(guide.value.toPrecision(7))} m
                </strong>
                <span>{guide.reference}</span>
                <span>
                  {t(
                    "기준점 · z = {0} m · r = {1} m",
                    Number(guide.origin[1].toPrecision(6)),
                    Number(guide.origin[0].toPrecision(6)),
                  )}
                </span>
                <span>
                  <b className="guide-z">+z</b> {t("꼬리 → 노즈 ·")}{" "}
                  <b className="guide-r">+r</b> {t("중심축 → 바깥")}
                </span>
                {mode === "2D" && guide.from[2] !== guide.to[2] && (
                  <span>
                    {t(
                      "2D는 측면 투영입니다. 면에 수직인 치수는 3D에서 확인하세요.",
                    )}
                  </span>
                )}
              </div>
            )}
          </div>
          <div className="metrics">
            <span>
              {t("기체 질량")}{" "}
              <strong>
                {preview.result.mass_properties.effective.mass_kg.toFixed(3)} kg
              </strong>
            </span>
            <span>
              {t("기체 CG")}{" "}
              <strong>
                {preview.result.mass_properties.effective.center_of_mass_m.toFixed(
                  4,
                )}{" "}
                m
              </strong>
            </span>
            {(lateral[0] !== 0 || lateral[1] !== 0) && (
              <span>
                {t("CG 축 외 X · Y")}{" "}
                <strong>
                  {(lateral[0] * 1000).toFixed(2)} ·{" "}
                  {(lateral[1] * 1000).toFixed(2)} mm
                </strong>
              </span>
            )}
            <span>
              {t("관성 I₁₁")}{" "}
              <strong>
                {preview.result.mass_properties.effective.inertia_kg_m2[0].toPrecision(
                  4,
                )}{" "}
                kg·m²
              </strong>
            </span>
            {stability && (
              <>
                <span>
                  {t("압력중심 CP · M {0}", stability.mach)}
                  <strong>{cp == null ? "—" : `${cp.toFixed(4)} m`}</strong>
                </span>
                <span>
                  {t(
                    "안정 여유{0}",
                    stability.includes_motor
                      ? t(" · 점화 → 연소 종료")
                      : t(" · 모터 없음"),
                  )}
                  <strong>
                    {marginText(stability)} ·{" "}
                    {t(stabilityLabels[stability.status])}
                  </strong>
                </span>
                {(stability.stages ?? []).slice(1).map((st) => (
                  <span key={st.stage_id}>
                    {t("{0} 안정 여유", st.name)}
                    <strong>
                      {marginText({ mach: stability.mach, ...st })} ·{" "}
                      {t(stabilityLabels[st.status])}
                    </strong>
                  </span>
                ))}
              </>
            )}
          </div>
          {issue && (
            <p className="notice warning" role="status">
              {issue}
            </p>
          )}
          <p className="caption" hidden={!airframe}>
            {t(
              "안정 여유 = (모터 포함 CG − CP) ÷ 최대 지름. 작은 받음각의 저속 값이며 1 cal 이상을 권장합니다. 기체 CG·관성은 모터 제외. 내부 형상은 배치 확인용 근사이며 구조·열 해석을 나타내지 않습니다.",
            )}
          </p>
        </>
      ) : w.previewState === "empty" ? (
        <div className="empty">
          <p>
            {t(
              "프로젝트 패널에서 부품을 추가하거나 STEP·STL 파일을 가져오면 여기에 표시됩니다.",
            )}
          </p>
          {!w.design.components.length && (
            <button
              type="button"
              onClick={() =>
                void w.act(async () => w.replace(await exampleDesign(), true))
              }
            >
              {t("예제 로켓 열기")}
            </button>
          )}
        </div>
      ) : (
        <p className="empty">{t("설계 형상을 계산하고 있습니다.")}</p>
      )}
    </section>
  );
}
