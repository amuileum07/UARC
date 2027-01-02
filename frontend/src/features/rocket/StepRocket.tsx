import { t, translateMessage } from "../../lib/i18n";
import { useState } from "react";
import { desktopApi } from "../../lib/bridge";
import type {
  RocketDesign,
  StepAirframe,
  StepRocketImport,
} from "../../lib/types";
import { useEnvironment, useWorkspace } from "../../workspace";
import { finSectionLabels } from "../../lib/forms";
import { InstallProgress } from "./InstallProgress";
import { useDesignImport } from "./useDesignImport";
import { Su2Controls, Su2Results } from "./Su2Controls";

function mm(metres: number) {
  return `${Number((metres * 1000).toFixed(2))} mm`;
}

function ImportNotes({ source }: { source: StepAirframe }) {
  return (
    <>
      <p>
        {t(
          "노즈 반경 RMS 오차 {0}%",
          (source.nose_error_fraction * 100).toFixed(2),
        )}
      </p>
      {source.excluded_solids.length > 0 && (
        <p>
          {t("제외한 내부 솔리드 #{0}", source.excluded_solids.join(", #"))}
        </p>
      )}
      <ul>
        {source.notes.map((note) => (
          <li key={note}>{translateMessage(note)}</li>
        ))}
      </ul>
    </>
  );
}

function Review({ result }: { result: StepRocketImport }) {
  const { design, mass_properties: report } = result;
  const source = design.step_airframe;
  const aero = report.aerodynamics;
  const sample = aero?.samples.find((row) => row.mach === 0.3);
  if (!source) return null;
  return (
    <section aria-label={t("STEP 변환 결과")}>
      <p role="status">{t("{0} · 분류 완료", source.filename)}</p>
      {design.components.map((part) => {
        const ids = source.component_solids[part.id];
        if (
          !ids ||
          (part.component_type !== "body_tube" &&
            part.component_type !== "surface")
        )
          return null;
        const shape = part.component_type === "surface" ? part.surface : null;
        return (
          <div key={part.id} className="step-part">
            <strong>
              {part.name} · #{ids.join(", #")}
            </strong>
            {part.component_type === "body_tube" && (
              <div>
                {t(
                  "지름 {0} · 길이 {1}",
                  mm(2 * part.outer_radius),
                  mm(part.length),
                )}
              </div>
            )}
            {shape?.surface_type === "nose" && (
              <div>{t("{0} · 길이 {1}", shape.kind, mm(shape.length))}</div>
            )}
            {shape?.surface_type === "tail" && (
              <div>
                {t(
                  "뒤쪽 지름 {0} → 앞쪽 지름 {1} · 길이 {2}",
                  mm(2 * shape.bottom_radius),
                  mm(2 * shape.top_radius),
                  mm(shape.length),
                )}
              </div>
            )}
            {shape && "n" in shape && (
              <div>
                {t(
                  "{0} {1}개 · 폭 {2} · 뿌리 시위 {3}",
                  shape.surface_type === "elliptical_fins"
                    ? t("타원형")
                    : t("사다리꼴"),
                  shape.n,
                  mm(shape.span),
                  mm(shape.root_chord),
                )}
                {"tip_chord" in shape && (
                  <> {t("· 끝 시위 {0}", mm(shape.tip_chord))}</>
                )}
              </div>
            )}
            <span className="muted">
              {t(
                "{0} · 두께 {1}",
                design.materials?.[part.material]?.name,
                mm(part.thickness),
              )}
              {part.component_type === "surface" && part.fin_section && (
                <> · {t(finSectionLabels[part.fin_section])}</>
              )}
            </span>
          </div>
        );
      })}
      <p>
        {t(
          "모터 제외 질량 {0} kg · 후단 기준 무게중심 {1}",
          report.effective.mass_kg.toFixed(3),
          mm(report.effective.center_of_mass_m),
        )}
      </p>
      {design.su2_drag && <Su2Results table={design.su2_drag} report={aero} />}
      {sample && !design.su2_drag && (
        <div className="step-part">
          <strong>{t("기준 대기 · Mach {0}", sample.mach)}</strong>
          <div>
            {t(
              "항력계수 연소 중 {0} · 연소 후 {1}",
              sample.total_on.toFixed(4),
              sample.total_off.toFixed(4),
            )}
          </div>
          {sample.cp_m != null && (
            <div>
              {t(
                "후단 기준 압력중심 {0} · 양력 기울기 {1} /rad",
                mm(sample.cp_m),
                sample.lift_slope_per_rad?.toFixed(2),
              )}
            </div>
          )}
        </div>
      )}
      {design.su2_drag ? (
        <details>
          <summary>{t("최초 STEP 변환 기록")}</summary>
          <ImportNotes source={source} />
        </details>
      ) : (
        <ImportNotes source={source} />
      )}
    </section>
  );
}

export function StepRocket() {
  const w = { ...useWorkspace(), ...useEnvironment() };
  const file = useDesignImport();
  const [solving, setSolving] = useState(false);
  const [pending, setPending] = useState<{
    base: RocketDesign;
    result: StepRocketImport;
  } | null>(null);
  const review = pending?.base === w.design ? pending.result : null;
  const source = w.design.step_airframe;
  const candidate = review?.design ?? w.design;
  const issue = !candidate.motor
    ? t("비행 전 모터를 선택하세요.")
    : w.elevationIssue ||
      (w.terrainBusy || w.weatherBusy
        ? t("지형·기상 자료를 갱신하고 있습니다.")
        : "");
  function choose() {
    setPending(null);
    void file.open(
      async () =>
        (await desktopApi()).import_step_rocket(JSON.stringify(w.design)),
      (result) => setPending({ base: w.design, result }),
    );
  }
  return (
    <details className="library-panel step-rocket">
      <summary>{t("전체 로켓 STEP 가져오기")}</summary>
      <p className="muted">
        {t(
          "노즈콘·원통 동체·원뿔형 트랜지션과 보트테일·대칭 단면 핀을 편집 가능한 부품으로 변환합니다. 적용 전에 재질과 기존 모터, 탑재물, 발사 조건을 확인하세요.",
        )}{" "}
        {t(
          "STEP 변환기가 없으면 처음 한 번 Open CASCADE(50~70 MB)를 자동으로 내려받아 앱 데이터 폴더에 설치합니다.",
        )}
      </p>
      <button type="button" disabled={file.busy || solving} onClick={choose}>
        {file.busy ? t("기체 분석 중…") : t("전체 STEP 선택")}
      </button>
      <InstallProgress busy={file.busy} />
      {file.error && (
        <>
          <p role="alert">{file.error}</p>
          <p className="muted">
            {t(
              "기체 전체가 아닌 부품 파일이면 아래 CAD 부품 추가에서 여세요. 형상과 질량을 그대로 쓸 수 있습니다.",
            )}
          </p>
        </>
      )}
      {review ? (
        <>
          <Review result={review} />
          {issue && <p role="status">{issue}</p>}
          <div className="button-row">
            <button
              type="button"
              className="primary"
              disabled={!!issue || solving}
              onClick={() => w.replace(review.design, false, "run")}
            >
              {t("적용 후 비행 실행")}
            </button>
            <button
              type="button"
              disabled={solving}
              onClick={() => w.replace(review.design, false, "apply")}
            >
              {t("설계에 적용")}
            </button>
            <button
              type="button"
              disabled={solving}
              onClick={() => setPending(null)}
            >
              {t("취소")}
            </button>
          </div>
        </>
      ) : (
        source && (
          <details>
            <summary>{t("가져온 원본 · {0}", source.filename)}</summary>
            <ImportNotes source={source} />
          </details>
        )
      )}
      {candidate.step_airframe && !file.busy && (
        <Su2Controls
          design={candidate}
          issue={issue}
          busy={solving}
          setBusy={setSolving}
          onSolved={(converted, simulate) => {
            setPending({ base: w.design, result: converted });
            if (simulate) w.replace(converted.design, false, "run");
          }}
        />
      )}
    </details>
  );
}
