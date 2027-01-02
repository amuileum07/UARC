import { t, translateMessage } from "../../lib/i18n";
import { useEffect, useRef, useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { finSectionLabels } from "../../lib/forms";
import type {
  DragReport,
  RocketDesign,
  StepRocketImport,
  Su2Drag,
  Su2Options,
} from "../../lib/types";
import { useWorkspace } from "../../workspace";

type FinSection = NonNullable<Su2Drag["fin_section"]>;
type BodyLayers = NonNullable<Su2Options["body_layers"]>;

const FIN_SECTION_LABELS: Record<FinSection, string> = finSectionLabels;

/** Empty when the mesher cannot reproduce the section and the user must choose. */
function designFinSection(design: RocketDesign): FinSection | "" {
  for (const part of design.components) {
    if (
      part.component_type === "surface" &&
      part.surface.surface_type?.endsWith("_fins")
    ) {
      const section = part.fin_section ?? "square";
      return section === "airfoil" ||
        section === "beveled" ||
        section === "rounded"
        ? ""
        : section;
    }
  }
  return "square";
}

export function Su2Controls({
  design,
  issue,
  busy,
  setBusy,
  onSolved,
}: {
  design: RocketDesign;
  issue: string;
  busy: boolean;
  setBusy: (value: boolean) => void;
  onSolved: (converted: StepRocketImport, simulate: boolean) => void;
}) {
  const w = useWorkspace();
  const [points, setPoints] = useState("0.05, 0.1, 0.3, 0.5");
  const [level, setLevel] = useState<Su2Drag["level"]>("standard");
  const [finSection, setFinSection] = useState<FinSection | "">(() =>
    designFinSection(design),
  );
  const [bodyLayers, setBodyLayers] = useState<BodyLayers>("off");
  const [iterations, setIterations] = useState<string>();
  const iterationLimit = iterations ?? (bodyLayers === "off" ? "1500" : "4500");
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const active = useRef(false);
  const latest = useRef(w.design);
  latest.current = w.design;
  const detectedFinSection = designFinSection(design);
  useEffect(() => {
    setFinSection(detectedFinSection);
  }, [detectedFinSection]);
  useEffect(
    () => () => {
      if (active.current) {
        void desktopApi()
          .then((api) => api.cancel_su2())
          .catch(() => {});
      }
      active.current = false;
    },
    [],
  );
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(async () => {
      try {
        const status = await (await desktopApi()).su2_status();
        if (status && active.current) setProgress(status);
      } catch {
        // The solve promise reports any transport error.
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  async function solve(simulate: boolean) {
    if (active.current) return;
    const startedDesign = w.design;
    active.current = true;
    setBusy(true);
    setError("");
    setProgress(t("외형 검사 중…"));
    try {
      const mach = points
        .trim()
        .split(/[,\s]+/)
        .map(Number);
      if (
        mach.length < 2 ||
        mach.length > 16 ||
        mach.some(
          (n, i) =>
            !Number.isFinite(n) ||
            n < 0.05 ||
            n > 3 ||
            (i > 0 && n <= mach[i - 1]),
        )
      )
        throw new Error(
          t("0.05~3 사이에서 마하수 2~16개를 오름차순으로 입력하세요."),
        );
      const limit = Number(iterationLimit);
      if (!Number.isInteger(limit) || limit < 400 || limit > 10000)
        throw new Error(t("반복 한도는 400~10,000 사이 정수로 입력하세요."));
      if (!finSection)
        throw new Error(t("이 핀 단면을 대신할 근사 단면을 선택하세요."));
      const options: Su2Options = {
        mach,
        level,
        iterations: limit,
        fin_section: finSection,
        body_layers: bodyLayers,
      };
      const result = await (
        await desktopApi()
      ).solve_su2(JSON.stringify(design), JSON.stringify(options));
      if (!active.current) return;
      if (latest.current !== startedDesign)
        throw new Error(
          t("해석 도중 설계가 변경되어 결과를 적용하지 않았습니다."),
        );
      onSolved(result, simulate);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      active.current = false;
      setBusy(false);
      setProgress("");
    }
  }
  return (
    <details className="su2-controls">
      <summary>{t("SU2 · 전체 기체 CFD 해석")}</summary>
      <p>
        {t(
          "STEP에서 변환한 외형을 사용합니다. 등간격 핀 한 세트와 닫힌 후단을 가정합니다. 아음속에서는 보트테일이 없어도 전체 항력을 크게 예측할 수 있습니다. 최고 마하수가 1.2 이하라면 형상 기반 모델을 먼저 검토하세요. 기존 3차원 해석은 보트테일의 항력 감소 효과를 특히 마하 1 부근과 초음속에서 크게 예측합니다. Gmsh 5.0.0(40~50 MB)이나 SU2 8.6.0(약 30 MB)이 없으면 첫 해석 때 공식 배포판을 자동으로 내려받아 앱 데이터 폴더에 설치합니다.",
        )}
      </p>
      <label>
        {t("마하수 (쉼표로 구분)")}
        <input
          value={points}
          disabled={busy}
          onChange={(e) => setPoints(e.target.value)}
        />
      </label>
      <label>
        {t("핀 단면 형상")}
        <select
          disabled={busy}
          value={finSection}
          onChange={(e) => setFinSection(e.target.value as FinSection)}
        >
          {!finSection && <option value="">{t("근사 단면 선택")}</option>}
          <option value="square">{t(FIN_SECTION_LABELS.square)}</option>
          <option value="double_wedge">
            {t(FIN_SECTION_LABELS.double_wedge)}
          </option>
          <option value="hexagonal">{t(FIN_SECTION_LABELS.hexagonal)}</option>
        </select>
      </label>
      <label>
        {t("격자 밀도")}
        <select
          disabled={busy}
          value={level}
          onChange={(e) => setLevel(e.target.value as Su2Drag["level"])}
        >
          <option value="preview">{t("빠른 확인")}</option>
          <option value="standard">{t("표준")}</option>
          <option value="fine">{t("세밀")}</option>
        </select>
      </label>
      <label>
        {t("동체·바닥 벽면 격자")}
        <select
          disabled={busy}
          value={bodyLayers}
          onChange={(e) => setBodyLayers(e.target.value as BodyLayers)}
        >
          <option value="off">{t("끄기 · 기존 3차원 SA")}</option>
          <option value="SST">{t("축대칭 SST + 3차원 핀 SA")}</option>
          <option value="SA">{t("축대칭 SA + 3차원 핀 SA")}</option>
        </select>
      </label>
      {bodyLayers !== "off" && (
        <p className="muted">
          {t(
            "마하수마다 동체와 바닥 압력을 별도로 계산합니다. 핀이 후류에 주는 영향은 빠집니다. 두 해석이 모두 수렴하고 동체의 최대 y+가 5 미만일 때만 적용합니다.",
          )}
        </p>
      )}
      <label>
        {t("해석별 최대 반복 횟수")}
        <input
          disabled={busy}
          type="number"
          min="400"
          max="10000"
          value={iterationLimit}
          onChange={(e) => setIterations(e.target.value)}
        />
      </label>
      <p className="muted">
        {t(
          "받음각 0°에서 압력항력(충격파·형상·기저 후류)을 SU2로 계산하고 압축성 난류 마찰항력을 결합해 기존 항력을 대체합니다. {0}천음속·초음속 비행에서는 실제 가공한 쐐기 또는 육각 베벨 핀 단면을 선택하세요.",
          design.angle_of_attack_drag !== "off" &&
            t("비행을 실행하면 이 값에 받음각 보정을 적용합니다. "),
        )}
      </p>
      {busy ? (
        <>
          <p role="status">{translateMessage(progress)}</p>
          <button
            type="button"
            onClick={() =>
              void w.act(async () => {
                await (await desktopApi()).cancel_su2();
              })
            }
          >
            {t("해석 취소")}
          </button>
        </>
      ) : (
        <>
          {issue && <p className="muted">{issue}</p>}
          <div className="button-row">
            <button
              type="button"
              className="primary"
              disabled={!!issue}
              onClick={() => void solve(true)}
            >
              {t("SU2 해석 후 비행 실행")}
            </button>
            <button type="button" onClick={() => void solve(false)}>
              {t("해석 결과 미리보기")}
            </button>
          </div>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}

export function Su2Results({
  table,
  report,
}: {
  table: Su2Drag;
  report?: DragReport | null;
}) {
  const last = table.samples[table.samples.length - 1];
  const hasBreakdown = table.samples[0]?.cd_pressure != null;
  const layered = table.body_layers && table.body_layers !== "off";
  const sectionLabel = t(FIN_SECTION_LABELS[table.fin_section ?? "square"]);
  return (
    <div className="su2-results">
      <p>
        <strong>
          SU2 {table.solver_version} ·{" "}
          {layered
            ? t("축대칭 동체 {0} + 3차원 핀 SA", table.body_layers)
            : "3D RANS-SA"}
        </strong>
      </p>
      <p>
        {t(
          "Gmsh {0} · {1} · 대칭 구간 1/{2} · 셀 {3}개 · 최소 SICN {4}",
          table.gmsh_version,
          sectionLabel,
          table.sectors,
          table.cells.toLocaleString(),
          table.min_sicn.toPrecision(3),
        )}
      </p>
      {table.min_sicn < 0.05 && (
        <p className="notice">
          {t(
            "품질이 낮은 사면체가 있습니다. 다른 격자 밀도로 계산한 항력과 비교하세요.",
          )}
        </p>
      )}
      {table.samples[0].mach < 1 && (
        <p className="notice warning" role="note">
          <strong>{t("아음속 항력 과대평가 주의")}</strong>{" "}
          {t(
            "보트테일이 없는 두 기체를 마하 0.9에서 비교했을 때 기존 SU2 3차원 세밀 격자로 계산한 전체 항력계수가 비행시험값(NACA RM L53I01)보다 32~59% 높았습니다. 최고 마하수가 1.2 이하이고 기체 형상이 맞으면 형상 기반 모델(transonic_v1)을 권장합니다.",
          )}
        </p>
      )}
      <div className="su2-table">
        <table>
          <caption>
            {t(
              "받음각 0° 전체 항력 · 기준 면적 {0} m²",
              table.reference_area_m2.toPrecision(5),
            )}
          </caption>
          <thead>
            <tr>
              <th>Mach</th>
              <th>Cd</th>
              {hasBreakdown && (
                <>
                  <th>{t("압력 Cd")}</th>
                  <th>{t("마찰 Cd")}</th>
                </>
              )}
              <th>{t("3D 반복")}</th>
              <th>{t("3D Cd 변동폭")}</th>
              <th>3D log₁₀ RMS(ρ)</th>
              <th>CP (m)</th>
              <th>C_Lα (/rad)</th>
            </tr>
          </thead>
          <tbody>
            {table.samples.map((row) => {
              const cp = report?.samples.find(
                (sample) => sample.mach === row.mach,
              );
              return (
                <tr key={row.mach}>
                  <th scope="row">{row.mach}</th>
                  <td>{row.cd.toFixed(5)}</td>
                  {hasBreakdown && (
                    <>
                      <td>{row.cd_pressure?.toFixed(5) ?? "–"}</td>
                      <td>{row.skin_friction?.toFixed(5) ?? "–"}</td>
                    </>
                  )}
                  <td>{row.iterations}</td>
                  <td>{row.cd_range.toExponential(1)}</td>
                  <td>{row.log_rms_density.toFixed(2)}</td>
                  <td>{cp?.cp_m?.toFixed(4) ?? "–"}</td>
                  <td>{cp?.lift_slope_per_rad?.toFixed(3) ?? "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {layered && (
        <>
          <div className="su2-table">
            <table>
              <caption>
                {t(
                  "바닥 압력 항력계수 비교 · 축대칭 {0} · 셀 {1}개",
                  table.body_layers,
                  table.body_cells?.toLocaleString(),
                )}
              </caption>
              <thead>
                <tr>
                  <th>Mach</th>
                  <th>{t("3D 바닥 Cd")}</th>
                  <th>{t("축대칭 바닥 Cd")}</th>
                  <th>{t("최대 y+")}</th>
                  <th>{t("축대칭 반복")}</th>
                  <th>{t("Cd 변동폭")}</th>
                  <th>log₁₀ RMS(ρ)</th>
                </tr>
              </thead>
              <tbody>
                {table.samples.map(
                  ({ mach, body_solution: body }) =>
                    body && (
                      <tr key={mach}>
                        <th scope="row">{mach}</th>
                        <td>{body.original_base_cd.toFixed(5)}</td>
                        <td>{body.base_cd.toFixed(5)}</td>
                        <td>{body.max_y_plus.toFixed(2)}</td>
                        <td>{body.iterations}</td>
                        <td>{body.cd_range.toExponential(1)}</td>
                        <td>{body.log_rms_density.toFixed(2)}</td>
                      </tr>
                    ),
                )}
              </tbody>
            </table>
          </div>
          <p className="muted">
            {t(
              "두 값 모두 계산값입니다. 전체 항력에는 바닥을 포함한 축대칭 동체 압력과 3차원 핀 압력을 사용합니다. 핀이 동체 후류에 주는 영향은 반영되지 않습니다.",
            )}
          </p>
        </>
      )}
      <p className="muted">
        {t(
          "{0}Mach {1} 미만은 첫 압력항력을 유지하고 Mach {2} 초과 시 중단합니다. 두 연소 상태에 같은 닫힌 후단 압력항력을 적용합니다. CP와 양력 기울기는 RocketPy 계산값입니다.",
          hasBreakdown
            ? t(
                "CFD 압력항력을 마하수별로 선형 보간하고 비행 고도의 레이놀즈수에 따른 압축성 난류 마찰항력을 더합니다. ",
              )
            : t("마지막 60회 평균 Cd를 선형 보간합니다. "),
          table.samples[0].mach,
          last.mach,
        )}
      </p>
      <p className="muted">
        {t(
          "표의 기준 대기는 288.15 K, 101325 Pa · 받음각 0°입니다. 배기 제트와 자연 층류-난류 천이는 포함하지 않으므로 격자 밀도를 바꾸어 민감도를 확인하세요.",
        )}
      </p>
    </div>
  );
}
