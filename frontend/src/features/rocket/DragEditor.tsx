import { t, translateMessage } from "../../lib/i18n";
import { ConfigFields } from "../../components/ConfigFields";
import { NumberField } from "../../components/Fields";
import { hasAirframe } from "../../lib/edit";
import type { LaunchGuide } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { ComponentDragEditor } from "./DesignTables";
import { CalibrationStatus } from "./FlightRecord";
import { Su2Results } from "./Su2Controls";

function IncidenceDragEditor() {
  const { design, edit } = useWorkspace();
  const mode = design.angle_of_attack_drag ?? "auto";
  const manual = !design.automatic_drag && !design.su2_drag;
  const enabled = mode === "niskanen_v1" || (mode === "auto" && !manual);
  return (
    <>
      <label className="field">
        {t("받음각 항력 보정")}
        <select
          value={mode}
          onChange={(event) =>
            edit(["angle_of_attack_drag"], event.target.value)
          }
        >
          <option value="auto">
            {t(
              "자동 · {0}",
              manual ? t("직접 입력 시 꺼짐") : t("이 모델에 적용"),
            )}
          </option>
          <option value="niskanen_v1">{t("적용 · Niskanen 근사")}</option>
          <option value="off">{t("끄기 · 기존 계산")}</option>
        </select>
      </label>
      <p className="muted">
        {enabled
          ? t(
              "발사대 위와 이탈 후 상대풍으로 받음각을 구해 축 방향 항력을 보정합니다. 0°에서는 그대로이고 17°에서 최대 30% 증가합니다. 큰 받음각과 고속에서는 오차가 클 수 있습니다.",
            )
          : t("기본 항력에 받음각 보정을 적용하지 않습니다.")}
        {manual &&
          t(
            " 직접 입력한 항력이 0° 기준일 때만 보정을 켜세요. 각도별 표에서 보정을 켜면 0° 값만 사용합니다.",
          )}
        {!!design.component_drag?.length &&
          t(" 부품 추가 항력은 별도로 더합니다.")}
      </p>
    </>
  );
}

const LAUNCH_GUIDES: Record<string, LaunchGuide> = {
  rail_button: {
    kind: "rail_button",
    count: 2,
    diameter_m: 0.011,
    height_m: 0.01,
  },
  launch_lug: { kind: "launch_lug", count: 1, diameter_m: 0.005 },
};

function LaunchGuideEditor() {
  const { design, edit } = useWorkspace();
  const guide = design.automatic_drag?.launch_guide ?? null;
  const path = ["automatic_drag", "launch_guide"];
  const millimeters = (value: number) => Number((value * 1000).toPrecision(10));
  return (
    <>
      <label className="field">
        {t("발사 안내 부품")}
        <select
          value={guide?.kind ?? "none"}
          onChange={(event) =>
            edit(path, LAUNCH_GUIDES[event.target.value] ?? null)
          }
        >
          <option value="none">{t("없음 또는 모름")}</option>
          <option value="rail_button">{t("레일 버튼")}</option>
          <option value="launch_lug">{t("발사 러그 (봉 안내관)")}</option>
        </select>
      </label>
      {guide && (
        <>
          <label className="field">
            {t("개수")}
            <select
              value={guide.count ?? 2}
              onChange={(event) =>
                edit([...path, "count"], Number(event.target.value))
              }
            >
              {[1, 2, 3, 4, 5, 6, 7, 8].map((count) => (
                <option key={count}>{count}</option>
              ))}
            </select>
          </label>
          <NumberField
            label={t("바깥지름")}
            unit="mm"
            value={millimeters(guide.diameter_m)}
            onChange={(value) => edit([...path, "diameter_m"], value / 1000)}
          />
          {guide.kind !== "launch_lug" && (
            <NumberField
              label={t("동체 표면에서 튀어나온 높이")}
              unit="mm"
              value={millimeters(guide.height_m ?? 0)}
              onChange={(value) => edit([...path, "height_m"], value / 1000)}
            />
          )}
        </>
      )}
    </>
  );
}

export function DragEditor() {
  const w = useWorkspace();
  const automatic = w.design.automatic_drag != null;
  const highSpeed = w.design.automatic_drag?.model === "compressible_v1";
  const transonic = w.design.automatic_drag?.model === "transonic_v1";
  const detailed =
    transonic || w.design.automatic_drag?.model === "subsonic_v2";
  const report =
    w.previewState === "ready" && w.preview?.design === w.design
      ? w.preview.result.mass_properties.aerodynamics
      : null;
  if (w.design.su2_drag)
    return (
      <fieldset>
        <legend>{t("기체 항력 · SU2")}</legend>
        <CalibrationStatus />
        <IncidenceDragEditor />
        {w.previewState === "invalid" && w.problems.preview && (
          <p className="notice warning" role="alert">
            {w.problems.preview}
          </p>
        )}
        <Su2Results table={w.design.su2_drag} report={report} />
        <p className="muted">
          {t(
            "새 해석은 프로젝트의 전체 로켓 STEP 가져오기에서 실행합니다. 해제하면 기존 수동 항력 곡선을 사용합니다.",
          )}
        </p>
        <button type="button" onClick={() => w.edit(["su2_drag"], null)}>
          {t("SU2 항력 해제")}
        </button>
      </fieldset>
    );
  return (
    <fieldset>
      <legend>{t("기체 항력")}</legend>
      <CalibrationStatus />
      <label className="field">
        {t("항력 계산 방식")}
        <select
          value={w.design.automatic_drag?.model ?? "manual"}
          onChange={(event) => {
            const model = event.target.value;
            const guide = w.design.automatic_drag?.launch_guide;
            w.edit(
              ["automatic_drag"],
              guide && (model === "transonic_v1" || model === "subsonic_v2")
                ? { model, launch_guide: guide }
                : model === "subsonic_v1" ||
                    model === "subsonic_v2" ||
                    model === "transonic_v1" ||
                    model === "compressible_v1"
                  ? { model }
                  : null,
            );
          }}
        >
          <option value="manual">{t("직접 입력 · 측정 곡선")}</option>
          <option value="transonic_v1">
            {t("형상 기반 Cd₀ · Mach 0–1.2 (권장)")}
          </option>
          <option value="subsonic_v2">{t("형상 기반 Cd₀ · Mach 0–0.7")}</option>
          <option value="compressible_v1">
            {t("형상 기반 Cd₀ · Mach 0–3 예비 추정")}
          </option>
          <option value="subsonic_v1">
            {t("형상 기반 Cd₀ · 기존 아음속 모델")}
          </option>
        </select>
      </label>
      <IncidenceDragEditor />
      {automatic ? (
        <>
          {highSpeed ? (
            <p className="muted">
              {t(
                "Mach 0–3의 영 받음각 축방향 항력 추정입니다. 원뿔형 노즈 (길이/직경 3–10), 동일 직경의 연속 동체, 사다리꼴 핀 3·4개를 지원합니다. 핀은 양 끝이 뾰족한 대칭 쐐기 단면을 가정하며, 두께/시위는 전체 폭에서 5% 이하, 중간 시위선 후퇴각은 ±10° 이내여야 합니다. 핀 질량·3D 형상은 평판 근사이므로, 실제 다듬은 핀은 부품의 실측 질량을 입력하세요.",
              )}
            </p>
          ) : transonic ? (
            <p className="muted">
              {t(
                "Mach 0–1.2의 영 받음각 축방향 항력 추정입니다. 아음속 항목(마찰, 기저, 핀 가장자리, 핀과 동체의 간섭, 발사 안내 부품)에 음속 근처의 노즈·핀·보트테일 파동 항력과 기저 항력 증가를 더합니다. 원뿔, 오자이브, 포물선, Haack 계열 노즈를 지원합니다. 공개된 학생 로켓 11대의 최고 고도와 비교한 오차는 평균 −5%, 범위 −19~+14%였습니다. 핀 단면에 따라 고도가 10% 이상 달라지므로 실제 단면을 꼭 고르세요.",
              )}
            </p>
          ) : detailed ? (
            <p className="muted">
              {t(
                "Mach 0–0.7의 영 받음각 축방향 항력 추정입니다. 마찰·기저 항력에 핀 앞뒤 가장자리, 핀과 동체의 간섭, 발사 안내 부품의 항력을 더합니다. 핀 단면은 핀 부품에서 고르세요. 공개된 비행시험과의 오차는 항력계수로 대략 −15~+25%였습니다.",
              )}
            </p>
          ) : (
            <p className="muted">
              {t(
                "기존 Mach 0–0.7 모델입니다. 뾰족한 노즈와 유선형 단면의 무경사 핀을 가정합니다. 천음속·초음속 항력은 포함하지 않습니다.",
              )}
            </p>
          )}
          {detailed && <LaunchGuideEditor />}
          <p className="muted">
            {detailed
              ? t(
                  "핀 뿌리 필렛, 그 밖의 돌출물과 박리 항력은 포함하지 않습니다. 지원 범위를 넘는 형상·속도는 오류로 중단됩니다.",
                )
              : t(
                  "{0}핀 끝·부품 간섭, 돌출물과 박리 항력은 포함하지 않습니다. 지원 범위를 넘는 형상·속도는 오류로 중단됩니다.",
                  highSpeed &&
                    t(
                      "초음속 원뿔 압력 계산은 NASA 기준표와 대조했습니다. 전체 항력을 NACA 비행시험과 비교하면 Mach 0.9에서 약 40%, Mach 1.2에서 약 10% 크게 나옵니다. Mach 1.2 이하 비행에는 권장 모델을 쓰세요. ",
                    ),
                )}
          </p>
          <p className="muted">
            {detailed
              ? t(
                  "부품 표면의 등가 모래 거칠기 ks를 반영합니다. 미지정 표면은 일반 도장면(20 µm)으로 가정하며 Ra는 자동 변환하지 않습니다. 실제 비행에서는 설정한 위치·기상의 레이놀즈수를 매 시간 적용합니다.",
                )
              : t(
                  "부품 표면의 등가 모래 거칠기 ks를 반영합니다. 미지정 표면은 매끈한 표면으로 가정하며 Ra는 자동 변환하지 않습니다. 실제 비행에서는 설정한 위치·기상의 레이놀즈수를 매 시간 적용합니다.",
                )}
          </p>
          {report ? (
            <>
              <table>
                <caption>
                  {t(
                    "받음각 0° · 기준 대기 {0} K · {1} Pa, A = {2} m²",
                    report.reference_temperature_k.toFixed(2),
                    report.reference_pressure_pa.toFixed(0),
                    report.reference_area_m2.toPrecision(5),
                  )}
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Mach</th>
                    <th scope="col">{t("연소 후 C_D")}</th>
                    <th scope="col">{t("연소 중 C_D")}</th>
                    {report.samples[0]?.cp_m != null && (
                      <>
                        <th scope="col">CP (m)</th>
                        <th scope="col">C_Lα (/rad)</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {report.samples.map((sample) => (
                    <tr key={sample.mach}>
                      <th scope="row">{sample.mach.toFixed(1)}</th>
                      <td>{sample.total_off.toFixed(4)}</td>
                      <td>{sample.total_on.toFixed(4)}</td>
                      {sample.cp_m != null && (
                        <>
                          <td>{sample.cp_m.toFixed(4)}</td>
                          <td>{sample.lift_slope_per_rad?.toFixed(3)}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {report.samples[0]?.cp_m != null && (
                <p className="muted">
                  {t(
                    "CP는 동체 후단에서 노즈 방향으로 잰 압력중심입니다. C_Lα는 받음각에 따른 양력계수 기울기입니다.",
                  )}
                </p>
              )}
              <details>
                <summary>{t("항력 성분 · 모델 가정")}</summary>
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Mach</th>
                      <th scope="col">{t("마찰")}</th>
                      <th scope="col">{t("형상 보정")}</th>
                      {(highSpeed || transonic) && (
                        <th scope="col">{t("노즈 압력")}</th>
                      )}
                      {(highSpeed || detailed) && (
                        <th scope="col">{t("핀 압력")}</th>
                      )}
                      {detailed && <th scope="col">{t("핀·동체 간섭")}</th>}
                      {detailed && <th scope="col">{t("발사 안내 부품")}</th>}
                      {transonic && <th scope="col">{t("보트테일 압력")}</th>}
                      {!!w.design.component_drag?.length && (
                        <th scope="col">{t("추가 · 연소 후")}</th>
                      )}
                      <th scope="col">{t("기저 · 연소 후")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.samples.map((sample) => (
                      <tr key={sample.mach}>
                        <th scope="row">{sample.mach.toFixed(1)}</th>
                        <td>{sample.skin_friction?.toFixed(4)}</td>
                        <td>{sample.form?.toFixed(4)}</td>
                        {(highSpeed || transonic) && (
                          <td>{sample.nose_pressure?.toFixed(4)}</td>
                        )}
                        {(highSpeed || detailed) && (
                          <td>{sample.fin_pressure?.toFixed(4)}</td>
                        )}
                        {detailed && (
                          <td>{(sample.interference ?? 0).toFixed(4)}</td>
                        )}
                        {detailed && (
                          <td>{(sample.launch_guide ?? 0).toFixed(4)}</td>
                        )}
                        {transonic && (
                          <td>{(sample.boattail_pressure ?? 0).toFixed(4)}</td>
                        )}
                        {!!w.design.component_drag?.length && (
                          <td>{(sample.component_off ?? 0).toFixed(4)}</td>
                        )}
                        <td>{sample.base_off?.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <ul>
                  {report.notes.map((note) => (
                    <li key={note}>{translateMessage(note)}</li>
                  ))}
                </ul>
              </details>
            </>
          ) : (
            <p className="muted">
              {w.previewState === "invalid"
                ? t("자동 항력을 계산할 수 없습니다. 입력 오류를 확인하세요.")
                : !hasAirframe(w.design)
                  ? t("외형 부품을 추가하면 항력을 계산합니다.")
                  : t("항력 미리보기를 계산하고 있습니다.")}
            </p>
          )}
        </>
      ) : (
        <>
          <ConfigFields
            schema={w.schema}
            object={w.design}
            path={[]}
            only={["power_off_drag", "power_on_drag"]}
          />
          <p className="muted">
            {t(
              "항력 표의 x축은 Mach입니다. 입력한 계수·곡선을 기본 항력으로 사용합니다. 모드를 바꿔도 직접 입력한 값은 보존됩니다.",
            )}
          </p>
        </>
      )}
      <ComponentDragEditor />
    </fieldset>
  );
}
