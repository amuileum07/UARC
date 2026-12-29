import { useState } from "react";
import { t, translateMessage } from "../../lib/i18n";
import { desktopApi } from "../../lib/bridge";
import {
  addModule,
  chooseRadio,
  MODULE_GROUPS,
  MODULES,
  RADIO_CHOICES,
  RADIO_NAMES,
  ratingOf,
  removeModule,
} from "../../lib/modules";
import { useWorkspace } from "../../workspace";
import { useDesignImport } from "./useDesignImport";

/** The rocket's circuit, or that of the ground station. */
export function CircuitImport({ ground = false }: { ground?: boolean }) {
  const { design, edit, change } = useWorkspace();
  const file = useDesignImport();
  const circuit = ground ? design.ground_station?.circuit : design.circuit;
  const path = ground ? ["ground_station", "circuit"] : ["circuit"];
  const title = ground ? t("지상국 회로도") : t("회로도 연결");
  const [selected, setSelected] = useState(MODULES[0].model);
  const imported = circuit?.format !== "manual" ? circuit : null;
  const families = Object.keys(RADIO_CHOICES).filter((model) =>
    circuit?.parts.some((p) => p.model === model),
  );

  return (
    <section className="library-panel" aria-label={title}>
      <div className="library-line">
        <strong>{title}</strong>
        <button
          type="button"
          disabled={file.busy}
          onClick={() =>
            void file.open(
              async () => {
                const api = await desktopApi();
                const input = JSON.stringify(design);
                return ground
                  ? api.import_ground_schematic(input)
                  : api.import_schematic(input);
              },
              (imported) => {
                if (ground) {
                  const { ground_station } = imported;
                  change((old) => ({ ...old, ground_station }));
                  return;
                }
                const { circuit, flight } = imported;
                if (!circuit) return;
                change((old) => ({
                  ...old,
                  circuit,
                  flight: {
                    ...old.flight,
                    sensors: flight.sensors ?? old.flight.sensors,
                  },
                }));
              },
            )
          }
        >
          {file.busy
            ? t("읽는 중…")
            : imported
              ? t("회로도 교체")
              : t("회로도 가져오기")}
        </button>
      </div>
      <p className="muted">
        {ground
          ? t(
              "지상국의 KiCad 회로도·넷리스트, TEL, 핀맵 CSV를 읽어 보드와 무선 모듈을 찾습니다.",
            )
          : t(
              "KiCad 회로도·넷리스트, TEL, 핀맵 CSV를 읽습니다. 모델이 하나로 확인된 센서는 현재 로켓에 적용하고, 통신 설정은 PC 검증에 사용합니다.",
            )}
      </p>
      {file.error && <p role="alert">{file.error}</p>}
      {circuit && (
        <>
          {imported && (
            <p role="status" title={imported.sha256 ?? undefined}>
              {t(
                "{0} · 인식 장치 {1}개{2}",
                imported.filename,
                imported.parts.filter((p) => !p.added).length,
                imported.net_count
                  ? t(" · 연결망 {0}개", imported.net_count)
                  : "",
              )}
            </p>
          )}
          {circuit.parts.map((p) => (
            <div key={p.reference}>
              <div className="library-line">
                <span>
                  {p.model}{" "}
                  <small>
                    {p.added
                      ? t("직접 추가")
                      : p.reference === p.model
                        ? ""
                        : p.reference}
                  </small>
                </span>
                {p.added ? (
                  <button
                    type="button"
                    aria-label={t("{0} 삭제", p.reference)}
                    disabled={file.busy}
                    onClick={() =>
                      edit(path, removeModule(circuit, p.reference))
                    }
                  >
                    {t("삭제")}
                  </button>
                ) : (
                  <small>{p.signals.join(" · ")}</small>
                )}
              </div>
              {ratingOf(circuit, p) && (
                <p className="muted">{t(ratingOf(circuit, p))}</p>
              )}
            </div>
          ))}
          {families.map((model) => (
            <label className="field" key={model}>
              {t("PC 검증용 {0} 통신 방식", model)}
              <select
                disabled={file.busy}
                value={
                  RADIO_CHOICES[model].find((c) =>
                    circuit.radios.some((r) => r.kind === c.kind),
                  )?.kind ?? ""
                }
                onChange={(event) =>
                  edit(
                    [...path, "radios"],
                    chooseRadio(circuit, model, event.target.value),
                  )
                }
              >
                <option value="">{t("사용 안 함")}</option>
                {RADIO_CHOICES[model].map((p) => (
                  <option key={p.kind} value={p.kind}>
                    {RADIO_NAMES[p.kind]}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {circuit.radios.map((r) => (
            <p key={r.kind}>
              {RADIO_NAMES[r.kind]} · {r.baud ?? 115200} baud ·{" "}
              {r.period_ms ?? 200} ms
            </p>
          ))}
          {circuit.notes.map((note) => (
            <p className="muted" key={note}>
              {translateMessage(note)}
            </p>
          ))}
          {!ground && (
            <p className="muted">
              {t(
                "센서 설정에서 모델과 장착 위치를 조정할 수 있습니다. 보드 핀과 로켓 질량은 그대로 유지됩니다.",
              )}
            </p>
          )}
          <button
            type="button"
            disabled={file.busy}
            onClick={() => {
              edit(path, null);
              file.clearError();
            }}
          >
            {!imported
              ? t("모듈 모두 삭제")
              : ground
                ? t("지상국 회로 연결 해제")
                : t("회로 연결 해제 · 센서 설정 유지")}
          </button>
        </>
      )}
      <div className="library-line">
        <select
          aria-label={t("추가할 모듈")}
          value={selected}
          disabled={file.busy}
          onChange={(event) => setSelected(event.target.value)}
        >
          {MODULE_GROUPS.map((group) => (
            <optgroup key={group} label={t(group)}>
              {MODULES.filter((m) => m.group === group).map(({ model }) => (
                <option key={model} value={model}>
                  {model}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <button
          type="button"
          disabled={file.busy || (circuit?.parts.length ?? 0) >= 128}
          onClick={() => {
            const module = MODULES.find((m) => m.model === selected);
            if (module) edit(path, addModule(circuit, module));
          }}
        >
          {t("모듈 추가")}
        </button>
      </div>
      {!ground && (
        <p className="muted">
          {t("기압계와 IMU는 비행 설정의 센서 설정에서 고릅니다.")}
        </p>
      )}
    </section>
  );
}
