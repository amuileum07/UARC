import { t, translateMessage } from "../../lib/i18n";
import { desktopApi } from "../../lib/bridge";
import type { Circuit } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { useDesignImport } from "./useDesignImport";

type Profile = Circuit["radios"][number];

const RADIO_CHOICES: Record<string, Profile[]> = {
  LoRa: [
    { kind: "lora-uart", baud: 9600, period_ms: 500 },
    { kind: "lora-rylr998", baud: 115200, period_ms: 500 },
    { kind: "lora-sx1262", baud: 115200, period_ms: 200 },
    { kind: "lora-sx1276", baud: 115200, period_ms: 200 },
  ],
  XBee: [
    { kind: "xbee3-802154", api: 1, baud: 115200, period_ms: 100 },
    { kind: "xbee3-zigbee", api: 2, baud: 115200, period_ms: 100 },
  ],
};

export function CircuitImport() {
  const { design, edit, change } = useWorkspace();
  const file = useDesignImport();
  const circuit = design.circuit;
  const modules = circuit?.parts.filter((p) => p.role === "radio");
  const options =
    modules?.length === 1 && Object.hasOwn(RADIO_CHOICES, modules[0].model)
      ? RADIO_CHOICES[modules[0].model]
      : null;

  return (
    <section className="library-panel" aria-label={t("회로도 연결")}>
      <div className="library-line">
        <strong>{t("회로도 연결")}</strong>
        <button
          type="button"
          disabled={file.busy}
          onClick={() =>
            void file.open(
              async () =>
                (await desktopApi()).import_schematic(JSON.stringify(design)),
              (imported) => {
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
            : circuit
              ? t("회로도 교체")
              : t("회로도 가져오기")}
        </button>
      </div>
      <p className="muted">
        {t(
          "KiCad 회로도·넷리스트, TEL, 핀맵 CSV를 읽습니다. 모델이 하나로 확인된 센서는 현재 로켓에 적용하고, 통신 설정은 PC 검증에 사용합니다.",
        )}
      </p>
      {file.error && <p role="alert">{file.error}</p>}
      {circuit && (
        <>
          <p role="status" title={circuit.sha256}>
            {t(
              "{0} · 인식 장치 {1}개{2}",
              circuit.filename,
              circuit.parts.length,
              circuit.net_count ? t(" · 연결망 {0}개", circuit.net_count) : "",
            )}
          </p>
          {circuit.parts.map((p) => (
            <div className="library-line" key={p.reference}>
              <span>
                {p.model} <small>{p.reference}</small>
              </span>
              <small>{p.signals.join(" · ")}</small>
            </div>
          ))}
          {options && circuit.radios.length <= 1 && (
            <label className="field">
              {t("PC 검증용 통신 방식")}
              <select
                disabled={file.busy}
                value={circuit.radios[0]?.kind ?? ""}
                onChange={(event) => {
                  const selected = options.find(
                    (p) => p.kind === event.target.value,
                  );
                  edit(["circuit", "radios"], selected ? [selected] : []);
                }}
              >
                <option value="">{t("사용 안 함")}</option>
                {options.map((p) => (
                  <option key={p.kind} value={p.kind}>
                    {p.kind}
                  </option>
                ))}
              </select>
            </label>
          )}
          {circuit.radios.map((r) => (
            <p key={r.kind}>
              {r.kind} · {r.baud ?? 115200} baud · {r.period_ms ?? 200} ms
            </p>
          ))}
          {circuit.notes.map((note) => (
            <p className="muted" key={note}>
              {translateMessage(note)}
            </p>
          ))}
          <p className="muted">
            {t(
              "센서 설정에서 모델과 장착 위치를 조정할 수 있습니다. 보드 핀과 로켓 질량은 그대로 유지됩니다.",
            )}
          </p>
          <button
            type="button"
            disabled={file.busy}
            onClick={() => {
              edit(["circuit"], null);
              file.clearError();
            }}
          >
            {t("회로 연결 해제 · 센서 설정 유지")}
          </button>
        </>
      )}
    </section>
  );
}
