import { t } from "../../lib/i18n";
import { useEffect, useRef, useState } from "react";
import { NumberField } from "../../components/Fields";
import { desktopApi } from "../../lib/bridge";
import { requiresAttitude } from "../../lib/replay";
import { telemetryColumns, telemetryLabels } from "../../lib/telemetry";
import type { TelemetryResult } from "../../lib/types";
import { useWorkspaceActions, useSimulation } from "../../workspace";

export function TelemetryQuery({
  onResult,
}: {
  onResult: (id: string, value: TelemetryResult | null) => void;
}) {
  const w = { ...useWorkspaceActions(), ...useSimulation() };
  const latestRun = useRef(w.selectedRun);
  useEffect(() => {
    latestRun.current = w.selectedRun;
    return () => {
      latestRun.current = "";
    };
  }, [w.selectedRun]);
  const available = telemetryColumns.filter(
    (key) =>
      w.result?.design.flight.simulation_mode !== "3 DOF" ||
      !requiresAttitude(key),
  );
  const [columns, setColumns] = useState(available);
  const [start, setStart] = useState<number | null>(null);
  const [end, setEnd] = useState<number | null>(null);
  const [points, setPoints] = useState(2000);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  return (
    <details>
      <summary>{t("조회 구간 · 변수 · 표시 점 수")}</summary>
      <label className="check">
        <input
          type="checkbox"
          checked={start !== null}
          onChange={(event) =>
            setStart(
              event.target.checked ? w.result?.summary.start_time_s || 0 : null,
            )
          }
        />
        {t("시작 시각 제한")}
      </label>
      {start !== null && (
        <NumberField
          label={t("조회 시작")}
          unit="s"
          value={start}
          onChange={setStart}
        />
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={end !== null}
          onChange={(event) =>
            setEnd(
              event.target.checked ? w.result?.summary.end_time_s || 0 : null,
            )
          }
        />
        {t("종료 시각 제한")}
      </label>
      {end !== null && (
        <NumberField
          label={t("조회 종료")}
          unit="s"
          value={end}
          onChange={setEnd}
        />
      )}
      <NumberField
        label={t("최대 표시 점 수")}
        unit="32~10000"
        integer
        value={points}
        onChange={setPoints}
      />
      <fieldset>
        <legend>{t("조회 변수 · 시간은 항상 포함")}</legend>
        {available.slice(1).map((key) => (
          <label className="check" key={key}>
            <input
              type="checkbox"
              checked={columns.includes(key)}
              onChange={(event) =>
                setColumns(
                  event.target.checked
                    ? [...columns, key]
                    : columns.filter((value) => value !== key),
                )
              }
            />
            {t(telemetryLabels[key])}
          </label>
        ))}
      </fieldset>
      <div className="button-row">
        <button
          type="button"
          disabled={
            busy ||
            columns.length < 2 ||
            points < 32 ||
            points > 10000 ||
            (start !== null && end !== null && start > end)
          }
          onClick={() => {
            const id = w.selectedRun;
            setBusy(true);
            void w.act(async () => {
              try {
                const value = await (
                  await desktopApi()
                ).get_telemetry(
                  id,
                  JSON.stringify({
                    columns,
                    start_time: start,
                    end_time: end,
                    max_points: points,
                    instruments: true,
                  }),
                );
                if (latestRun.current === id) {
                  onResult(id, value);
                  setMessage(
                    t(
                      "{0}행 중 {1}행 표시{2}",
                      value.matched_rows,
                      value.returned_rows,
                      value.decimated ? t(" · 축약됨") : "",
                    ),
                  );
                }
              } finally {
                setBusy(false);
              }
            });
          }}
        >
          {busy ? t("조회 중…") : t("조회 적용")}
        </button>
        <button
          type="button"
          onClick={() => {
            onResult(w.selectedRun, null);
            setMessage(t("전체 기본 조회를 표시합니다."));
          }}
        >
          {t("기본 조회 표시")}
        </button>
      </div>
      <p role="status">{message}</p>
      <p className="muted">
        {t(
          "표시 자료만 제한합니다. 저장된 원본과 CSV 내보내기는 전체 수치를 사용합니다.",
        )}
      </p>
    </details>
  );
}
