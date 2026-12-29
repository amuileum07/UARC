import { Fragment, useState } from "react";
import { t } from "../../lib/i18n";
import {
  addMcuRadio,
  chooseGps,
  EBIMU_BAUDS,
  MAX_RADIOS,
  MCU_GPS,
  MCU_SERIAL_PORTS,
  parsePins,
} from "../../lib/mcu";
import type { McuSettings } from "../../lib/types";
import { MacField, PhoneFields, RadioFields } from "./RadioFields";

const FRAM_ADDRESSES = [0x50, 0x51, 0x52, 0x53, 0x54, 0x55, 0x56, 0x57];
const NOSE_AXES = ["+z", "-z", "+y", "-y", "+x", "-x"] as const;

/** Pins, serial modules and radios of one board. */
export function PinSettings({
  settings,
  parachutes,
  save,
}: {
  settings: McuSettings;
  parachutes: number;
  save: (next: McuSettings) => void;
}) {
  const [error, setError] = useState("");
  function pinField(label: string, value: number[], max: number) {
    return (apply: (pins: number[]) => Partial<McuSettings>) => (
      <label>
        {label}
        <input
          key={value.join()}
          defaultValue={value.join(", ")}
          placeholder={max > 1 ? "40, 39" : t("사용 안 함")}
          maxLength={60}
          onBlur={(e) => {
            const pins = parsePins(e.target.value);
            if (!pins || pins.length > max) {
              setError(t("핀 번호를 숫자로 입력하세요. 예: 40, 39"));
              return;
            }
            setError("");
            if (pins.join() !== value.join())
              save({ ...settings, ...apply(pins) });
          }}
        />
      </label>
    );
  }
  function level(
    label: string,
    field: "deploy_level" | "arm_level" | "launch_level",
    fallback: "high" | "low",
  ) {
    return (
      <label>
        {label}
        <select
          value={settings[field] ?? fallback}
          onChange={(e) =>
            save({
              ...settings,
              [field]: e.target.value === "low" ? "low" : "high",
            })
          }
        >
          <option value="high">HIGH</option>
          <option value="low">LOW</option>
        </select>
      </label>
    );
  }
  function number(
    label: string,
    field:
      | "earliest_s"
      | "latest_s"
      | "battery_v"
      | "battery_divider"
      | "main_tolerance_m",
    fallback: number,
  ) {
    const value = settings[field] ?? fallback;
    return (
      <label>
        {label}
        <input
          key={value}
          type="number"
          step="0.1"
          defaultValue={value}
          onBlur={(e) => {
            const next = e.target.valueAsNumber;
            if (Number.isFinite(next) && next !== value)
              save({ ...settings, [field]: next });
          }}
        />
      </label>
    );
  }
  const ports = Array.from(
    { length: MCU_SERIAL_PORTS[settings.board] },
    (_, i) => i + 1,
  );
  function port(label: string, field: "gps_serial" | "imu_serial") {
    return (
      <label>
        {label}
        <select
          value={settings[field] ?? ""}
          onChange={(e) =>
            save({ ...settings, [field]: Number(e.target.value) || null })
          }
        >
          <option value="">{t("연결 안 함")}</option>
          {ports.map((n) => (
            <option key={n} value={n}>
              Serial{n}
            </option>
          ))}
        </select>
      </label>
    );
  }
  function model(
    label: string,
    value: string,
    table: Record<string, { name: string }>,
    choose: (settings: McuSettings, model: string) => McuSettings,
  ) {
    return (
      <label>
        {label}
        <select
          value={value}
          onChange={(e) => save(choose(settings, e.target.value))}
        >
          {Object.entries(table).map(([key, { name }]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const gpsBaud = settings.gps_baud ?? 115200;
  const radios = settings.radios ?? [];
  const rocket = settings.site !== "ground";
  return (
    <>
      {rocket && (
        <div className="mcu-pins">
          {pinField(
            parachutes > 1 ? t("첫 낙하산 사출 핀") : t("사출 핀"),
            settings.deploy_pins ?? [],
            8,
          )((deploy_pins) => ({ deploy_pins }))}
          {level(t("사출할 때 전압"), "deploy_level", "high")}
          {pinField(
            t("무장 스위치 핀"),
            settings.arm_pin == null ? [] : [settings.arm_pin],
            1,
          )(([pin]) => ({ arm_pin: pin ?? null }))}
          {level(t("무장했을 때 전압"), "arm_level", "low")}
          {pinField(
            t("발사 감지선 핀"),
            settings.launch_pin == null ? [] : [settings.launch_pin],
            1,
          )(([pin]) => ({ launch_pin: pin ?? null }))}
          {level(t("발사 후 전압"), "launch_level", "high")}
          {(parachutes > 1 || !!settings.main_pins?.length) && (
            <>
              {pinField(
                t("주 낙하산 사출 핀"),
                settings.main_pins ?? [],
                8,
              )((main_pins) => ({ main_pins }))}
              {number(
                t("주 낙하산 고도 허용 오차 (m)"),
                "main_tolerance_m",
                50,
              )}
            </>
          )}
        </div>
      )}
      <div className="mcu-pins">
        {port(t("GPS 포트"), "gps_serial")}
        {settings.gps_serial == null ? (
          <span />
        ) : (
          model(t("GPS 모델"), settings.gps_model ?? "m10", MCU_GPS, chooseGps)
        )}
        {settings.gps_serial != null && (
          <label>
            {t("GPS 속도 (baud)")}
            <input
              key={gpsBaud}
              type="number"
              min={4800}
              max={921600}
              defaultValue={gpsBaud}
              onBlur={(e) => {
                const next = e.target.valueAsNumber;
                if (Number.isInteger(next) && next !== gpsBaud)
                  save({ ...settings, gps_baud: next });
              }}
            />
          </label>
        )}
        {settings.gps_serial != null && <span />}
        {port(t("EBIMU 포트"), "imu_serial")}
        {settings.imu_serial != null && (
          <>
            <label>
              {t("EBIMU 속도 (baud)")}
              <select
                value={settings.imu_baud ?? 115200}
                onChange={(e) => {
                  const baud = EBIMU_BAUDS.find(
                    (b) => b === Number(e.target.value),
                  );
                  if (baud) save({ ...settings, imu_baud: baud });
                }}
              >
                {EBIMU_BAUDS.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("EBIMU에 저장한 설정")}
              <input
                key={settings.imu_setup}
                defaultValue={settings.imu_setup ?? ""}
                placeholder="<sor10><soa1>"
                maxLength={200}
                onBlur={(e) => {
                  const imu_setup = e.target.value.replace(/\s/g, "");
                  if (imu_setup !== (settings.imu_setup ?? ""))
                    save({ ...settings, imu_setup });
                }}
              />
            </label>
            <span />
          </>
        )}
        <label>
          {t("I²C FRAM 주소")}
          <select
            value={settings.fram_address ?? ""}
            onChange={(e) =>
              save({
                ...settings,
                fram_address: Number(e.target.value) || null,
              })
            }
          >
            <option value="">{t("연결 안 함")}</option>
            {FRAM_ADDRESSES.map((address) => (
              <option key={address} value={address}>
                {`0x${address.toString(16)}`}
              </option>
            ))}
          </select>
        </label>
        {pinField(
          t("SPI 플래시 CS 핀"),
          settings.flash_cs_pin == null ? [] : [settings.flash_cs_pin],
          1,
        )(([pin]) => ({ flash_cs_pin: pin ?? null }))}
        {pinField(
          t("배터리 측정 핀"),
          settings.battery_pins ?? [],
          4,
        )((battery_pins) => ({ battery_pins }))}
        {(settings.battery_pins ?? []).length > 0 && (
          <>
            {number(t("배터리 전압 (V)"), "battery_v", 7.4)}
            {number(t("분압비 (배터리 ÷ 핀)"), "battery_divider", 3)}
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {settings.board.startsWith("esp32") && (
        <>
          <MacField settings={settings} save={save} />
          <PhoneFields settings={settings} save={save} />
        </>
      )}
      {radios.map((radio, index) => (
        <RadioFields
          // biome-ignore lint/suspicious/noArrayIndexKey: a radio has no name but its place in the list
          key={index}
          mcu={settings}
          index={index}
          radio={radio}
          ports={ports}
          save={(next) =>
            save({
              ...settings,
              radios: radios.flatMap((r, i) =>
                i !== index ? [r] : next ? [next] : [],
              ),
            })
          }
        />
      ))}
      {radios.length < MAX_RADIOS && (
        <button type="button" onClick={() => save(addMcuRadio(settings))}>
          {t("무선 모듈 연결 추가")}
        </button>
      )}
      {rocket && (
        <details>
          <summary>{t("SPI로 연결한 센서")}</summary>
          <div className="mcu-pins">
            {(
              [
                [t("IMU CS 핀"), "imu_cs_pin"],
                [t("BMI088 자이로 CS 핀"), "gyro_cs_pin"],
                [t("기압계 CS 핀"), "baro_cs_pin"],
              ] as const
            ).map(([label, field]) => {
              const pin = settings[field];
              return (
                <Fragment key={field}>
                  {pinField(
                    label,
                    pin == null ? [] : [pin],
                    1,
                  )(([next]) => ({ [field]: next ?? null }))}
                </Fragment>
              );
            })}
          </div>
          <p className="muted">
            {t(
              "비워 두면 I²C로 연결합니다. 센서 모델은 센서 설정에서 고르세요.",
            )}
          </p>
        </details>
      )}
      {rocket && (
        <details>
          <summary>{t("센서 방향 · 합격 기준")}</summary>
          <div className="mcu-pins">
            <label>
              {t("로켓 앞쪽을 향한 IMU 축")}
              <select
                value={settings.nose_axis ?? "+z"}
                onChange={(e) => {
                  const axis = NOSE_AXES.find((a) => a === e.target.value);
                  if (axis) save({ ...settings, nose_axis: axis });
                }}
              >
                {NOSE_AXES.map((axis) => (
                  <option key={axis} value={axis}>
                    {axis.toUpperCase()}
                  </option>
                ))}
              </select>
            </label>
            <span />
            {number(t("최고점 기준 가장 이른 사출 (s)"), "earliest_s", -0.5)}
            {number(t("최고점 기준 가장 늦은 사출 (s)"), "latest_s", 2)}
          </div>
        </details>
      )}
    </>
  );
}
