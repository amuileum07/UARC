import { useState } from "react";
import { NumberField } from "../../components/Fields";
import {
  FAR_M,
  groundPlace,
  groundPolar,
  newGroundStation,
} from "../../lib/ground";
import { t } from "../../lib/i18n";
import type { GroundStation } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { CircuitImport } from "./CircuitImport";

const round = (value: number, digits: number) => Number(value.toFixed(digits));

/** Where the ground station stands, its antenna and its circuit. */
export function GroundPlace() {
  const { design, edit } = useWorkspace();
  const [polar, setPolar] = useState(true);
  const pad = design.environment;
  const station = design.ground_station;
  const set = (next: Partial<GroundStation>) =>
    station && edit(["ground_station"], { ...station, ...next });
  if (!station)
    return (
      <section aria-label={t("지상국")}>
        <div className="library-line">
          <strong>{t("지상국")}</strong>
          <button
            type="button"
            onClick={() => edit(["ground_station"], newGroundStation(pad))}
          >
            {t("지상국 추가")}
          </button>
        </div>
        <p className="muted">
          {t(
            "지상국의 위치, 회로, 코드를 넣으면 로켓 코드와 함께 실행해 비행 중 통신이 되는지 확인합니다.",
          )}
        </p>
      </section>
    );
  const { distance, bearing } = groundPolar(pad, station);
  return (
    <section aria-label={t("지상국")}>
      <div className="library-line">
        <strong>{t("지상국")}</strong>
        <button type="button" onClick={() => edit(["ground_station"], null)}>
          {t("지상국 위치·회로 삭제")}
        </button>
      </div>
      <label className="field">
        {t("위치 입력 방법")}
        <select
          value={polar ? "polar" : "map"}
          onChange={(e) => setPolar(e.target.value === "polar")}
        >
          <option value="polar">{t("발사점에서 거리·방향")}</option>
          <option value="map">{t("위도·경도")}</option>
        </select>
      </label>
      {polar ? (
        <>
          <NumberField
            label={t("발사점에서 거리")}
            unit="m"
            value={round(distance, 2)}
            onChange={(next) =>
              next >= 0 &&
              next <= 100_000 &&
              set(groundPlace(pad, next, bearing))
            }
          />
          <NumberField
            label={t("방향 · 북 0, 동 90")}
            unit="°"
            value={round(bearing, 2)}
            onChange={(next) => set(groundPlace(pad, distance, next))}
          />
          <p className="muted">
            {round(station.latitude, 6)}°, {round(station.longitude, 6)}°
          </p>
        </>
      ) : (
        <>
          <NumberField
            label={t("위도")}
            unit="°"
            value={round(station.latitude, 7)}
            onChange={(latitude) =>
              Math.abs(latitude) <= 90 && set({ latitude })
            }
          />
          <NumberField
            label={t("경도")}
            unit="°"
            value={round(station.longitude, 7)}
            onChange={(longitude) =>
              Math.abs(longitude) <= 180 && set({ longitude })
            }
          />
          <p className="muted">
            {t(
              "발사점에서 {0} m, 북쪽 기준 {1}°",
              distance.toFixed(0),
              bearing.toFixed(0),
            )}
          </p>
        </>
      )}
      <p className="muted">
        {t("지도의 ‘지상국 위치 선택’으로도 정할 수 있습니다.")}
      </p>
      {distance > FAR_M && (
        <p className="notice warning" role="status">
          {t(
            "지상국이 발사점에서 {0} km 떨어져 있습니다. 발사장을 바꿨다면 지상국 위치도 다시 정하세요.",
            (distance / 1000).toFixed(1),
          )}
        </p>
      )}
      <details>
        <summary>{t("안테나 · 고도")}</summary>
        <label className="field">
          <span>
            <input
              type="checkbox"
              checked={station.elevation_m == null}
              onChange={(e) =>
                set({ elevation_m: e.target.checked ? null : pad.elevation })
              }
            />{" "}
            {t("발사장과 같은 고도")}
          </span>
        </label>
        {station.elevation_m != null && (
          <NumberField
            label={t("지상국 고도")}
            unit="m"
            value={station.elevation_m}
            onChange={(elevation_m) => set({ elevation_m })}
          />
        )}
        <NumberField
          label={t("안테나 높이")}
          unit="m"
          value={station.antenna_height_m ?? 1.5}
          onChange={(antenna_height_m) =>
            antenna_height_m > 0 && set({ antenna_height_m })
          }
        />
        <NumberField
          label={t("안테나 이득")}
          unit="dBi"
          value={station.antenna_gain_dbi ?? 2}
          onChange={(antenna_gain_dbi) => set({ antenna_gain_dbi })}
        />
        <NumberField
          label={t("여유 손실")}
          unit="dB"
          value={station.loss_db ?? 10}
          onChange={(loss_db) => loss_db >= 0 && set({ loss_db })}
        />
        <p className="muted">
          {t(
            "여유 손실은 안테나 방향, 케이블, 동체 때문에 약해지는 양을 어림한 값입니다. 측정한 값이 있으면 바꾸세요. 지형에 가리는 손실은 계산하지 않습니다.",
          )}
        </p>
      </details>
      <CircuitImport ground />
    </section>
  );
}
