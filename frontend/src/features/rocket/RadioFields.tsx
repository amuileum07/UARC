import { Fragment, useState } from "react";
import { t } from "../../lib/i18n";
import {
  baseMac,
  chooseMcuRadio,
  freePort,
  MCU_RADIOS,
  parseHex,
  parseMac,
  parsePins,
  type SpiPin,
  xbeeSerial,
} from "../../lib/mcu";
import type { McuRadio, McuSettings } from "../../lib/types";

const BAUDS = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] as const;

/** One text box that saves on leaving it, or says why it cannot. */
function TextField({
  label,
  value,
  placeholder,
  parse,
  complain,
  wide = false,
  maxLength = 40,
  save,
}: {
  label: string;
  value: string;
  placeholder?: string;
  /** The value to save, or undefined for text that makes no sense. */
  parse: (text: string) => string | undefined;
  complain: string;
  /** Take the whole row, for a long address. */
  wide?: boolean;
  maxLength?: number;
  save: (value: string) => void;
}) {
  const [error, setError] = useState("");
  return (
    <label className={wide ? "wide" : undefined}>
      {label}
      <input
        key={value}
        defaultValue={value}
        placeholder={placeholder}
        maxLength={maxLength}
        spellCheck={false}
        aria-invalid={!!error}
        onBlur={(e) => {
          const next = parse(e.target.value.trim());
          setError(next === undefined ? complain : "");
          if (next !== undefined && next !== value) save(next);
        }}
      />
      {error && <small className="field-error">{error}</small>}
    </label>
  );
}

/** The address that ESP-NOW and WiFi use to tell boards apart. */
export function MacField({
  settings,
  save,
}: {
  settings: McuSettings;
  save: (next: McuSettings) => void;
}) {
  return (
    <>
      <div className="mcu-pins">
        <TextField
          wide
          label={t("이 보드의 WiFi MAC 주소")}
          value={settings.mac ?? ""}
          placeholder={baseMac(settings)}
          parse={(text) => (text ? (parseMac(text) ?? undefined) : "")}
          complain={t("MAC 주소를 24:0A:C4:12:34:56처럼 입력하세요.")}
          save={(mac) => save({ ...settings, mac: mac || null })}
        />
      </div>
      <p className="muted">
        {t(
          "실제 보드에서 WiFi.macAddress()로 확인한 값을 넣으세요. ESP-NOW는 상대 코드에 적은 MAC과 이 값이 같아야 통신합니다. 비워 두면 {0} 주소를 씁니다.",
          baseMac({ ...settings, mac: null }),
        )}
      </p>
    </>
  );
}

/** A phone beside the board that uses its web page or Bluetooth. */
export function PhoneFields({
  settings,
  save,
}: {
  settings: McuSettings;
  save: (next: McuSettings) => void;
}) {
  const phone = settings.phone ?? "none";
  const KINDS = {
    none: t("사용 안 함"),
    web: t("WiFi로 웹페이지 열기"),
    ble: t("BLE로 연결"),
    ...(settings.board === "esp32" && { spp: t("블루투스 시리얼로 연결") }),
  };
  return (
    <>
      <div className="mcu-pins">
        <label className="wide">
          {t("가상 휴대폰")}
          <select
            value={phone}
            onChange={(e) => {
              const next = (["none", "web", "ble", "spp"] as const).find(
                (kind) => kind === e.target.value,
              );
              if (next) save({ ...settings, phone: next });
            }}
          >
            {Object.entries(KINDS).map(([kind, name]) => (
              <option key={kind} value={kind}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {phone === "web" && (
          <TextField
            wide
            label={t("열 웹페이지 주소")}
            value={settings.phone_path ?? "/"}
            placeholder="/"
            maxLength={128}
            parse={(text) =>
              /^\/[!-~]{0,127}$/.test(text || "/") ? text || "/" : undefined
            }
            complain={t("/data처럼 /로 시작하는 주소를 입력하세요.")}
            save={(phone_path) => save({ ...settings, phone_path })}
          />
        )}
        {(phone === "ble" || phone === "spp") && (
          <TextField
            wide
            label={t("연결한 뒤 보낼 글자")}
            value={settings.phone_text ?? ""}
            placeholder={t("보내지 않음")}
            maxLength={100}
            parse={(text) => text}
            complain=""
            save={(phone_text) => save({ ...settings, phone_text })}
          />
        )}
      </div>
      {phone !== "none" && (
        <p className="muted">
          {t(
            "보드 옆 100 m 안에 있는 휴대폰이 코드의 웹페이지나 블루투스에 접속합니다. 주고받은 내용은 시리얼 출력에 [UARC] phone으로 표시됩니다.",
          )}
        </p>
      )}
    </>
  );
}

/** Wiring and address of one radio. Empty boxes keep what the module ships with. */
export function RadioFields({
  mcu,
  index,
  radio,
  ports,
  save,
}: {
  mcu: McuSettings;
  index: number;
  radio: McuRadio;
  ports: number[];
  save: (next: McuRadio | null) => void;
}) {
  const info = MCU_RADIOS[radio.model ?? "e220"];
  function number(
    label: string,
    field: "channel" | "network" | "address" | "key",
    range: { min: number; max: number; ships: number },
  ) {
    const base = info.xbee && field !== "key" ? 16 : 10;
    const show = (n: number) => n.toString(base).toUpperCase();
    const optional = field === "channel" || field === "network";
    const value = radio[field];
    return (
      <TextField
        label={base === 16 ? t("{0} (16진수)", label) : label}
        value={value == null || (!optional && !value) ? "" : show(value)}
        placeholder={show(range.ships)}
        parse={(text) => {
          if (!text) return "";
          const digits = base === 16 ? /^(0x)?[0-9a-f]+$/i : /^\d+$/;
          const next = digits.test(text) ? Number.parseInt(text, base) : -1;
          return next >= range.min && next <= range.max
            ? show(next)
            : undefined;
        }}
        complain={t(
          "{0}~{1} 사이로 입력하세요.",
          show(range.min),
          show(range.max),
        )}
        save={(text) =>
          save({
            ...radio,
            [field]: text ? Number.parseInt(text, base) : optional ? null : 0,
          })
        }
      />
    );
  }
  function pin(label: string, field: "m0_pin" | "m1_pin" | "aux_pin" | SpiPin) {
    const value = radio[field];
    return (
      <TextField
        label={label}
        value={value == null ? "" : String(value)}
        placeholder={t("사용 안 함")}
        parse={(text) => {
          const pins = parsePins(text);
          return pins && pins.length < 2 ? pins.join() : undefined;
        }}
        complain={t("핀 번호 하나를 숫자로 입력하세요.")}
        save={(text) => save({ ...radio, [field]: text ? Number(text) : null })}
      />
    );
  }
  function address64(
    label: string,
    field: "serial_number" | "destination",
    ships: string,
  ) {
    const value = radio[field];
    return (
      <TextField
        label={label}
        value={value && value !== ships ? value : ""}
        placeholder={ships}
        wide
        parse={(text) => (text ? (parseHex(text, 16) ?? undefined) : "")}
        complain={t("16진수 16자리로 입력하세요.")}
        save={(text) =>
          save({
            ...radio,
            [field]: text || (field === "destination" ? ships : null),
          })
        }
      />
    );
  }
  const wide = { min: 0, max: 0xffff, ships: 0 };
  const noPort = radio.serial == null && freePort(mcu) === null;
  return (
    <fieldset>
      <legend>
        {info.spi
          ? t("무선 모듈 · SPI")
          : t("무선 모듈 · Serial{0}", radio.serial ?? "")}
      </legend>
      <div className="mcu-pins">
        <label>
          {t("무선 모듈 모델")}
          <select
            value={radio.model ?? "e220"}
            onChange={(e) => save(chooseMcuRadio(mcu, radio, e.target.value))}
          >
            {Object.entries(MCU_RADIOS).map(([key, { name, spi }]) => (
              <option key={key} value={key} disabled={noPort && !spi}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {info.spi &&
          (Object.entries(info.spi) as [SpiPin, string][]).map(
            ([field, name]) => (
              <Fragment key={field}>
                {pin(t("무선 칩 {0} 핀", name), field)}
              </Fragment>
            ),
          )}
        {!info.spi && (
          <>
            <label>
              {t("무선 모듈 포트")}
              <select
                value={radio.serial ?? ""}
                onChange={(e) =>
                  save({ ...radio, serial: Number(e.target.value) })
                }
              >
                {ports.map((n) => (
                  <option key={n} value={n}>
                    Serial{n}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("무선 모듈 속도 (baud)")}
              <select
                value={radio.baud ?? 9600}
                onChange={(e) => {
                  const baud = BAUDS.find((b) => b === Number(e.target.value));
                  if (baud) save({ ...radio, baud });
                }}
              >
                {BAUDS.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        {info.set && pin(t("무선 모듈 SET 핀"), "m0_pin")}
        {info.pins && (
          <>
            {pin(t("무선 모듈 M0 핀"), "m0_pin")}
            {pin(t("무선 모듈 M1 핀"), "m1_pin")}
            {pin(t("무선 모듈 AUX 핀"), "aux_pin")}
          </>
        )}
        {info.channel &&
          number(
            radio.model === "rylr998" ? t("주파수 (kHz)") : t("채널"),
            "channel",
            info.channel,
          )}
        {info.network &&
          number(
            info.xbee ? t("PAN ID") : t("네트워크 ID"),
            "network",
            info.network,
          )}
        {info.airRates && (
          <label>
            {t("전파 속도 (bps)")}
            <select
              value={radio.air_rate ?? info.airRate}
              onChange={(e) =>
                save({ ...radio, air_rate: Number(e.target.value) })
              }
            >
              {info.airRates.map((rate) => (
                <option key={rate} value={rate}>
                  {rate}
                </option>
              ))}
            </select>
          </label>
        )}
        {info.address &&
          number(
            info.xbee ? t("이 모듈의 짧은 주소 MY") : t("이 모듈의 주소"),
            "address",
            wide,
          )}
        {info.key && number(t("암호 키"), "key", wide)}
        {info.fixed && (
          <label className="wide">
            {t("전송 방식")}
            <select
              value={radio.fixed ? "fixed" : "plain"}
              onChange={(e) =>
                save({ ...radio, fixed: e.target.value === "fixed" })
              }
            >
              <option value="plain">{t("그대로 전송")}</option>
              <option value="fixed">{t("앞 3바이트로 주소·채널 지정")}</option>
            </select>
          </label>
        )}
        {info.xbee && (
          <>
            {address64(
              t("이 모듈의 주소 SH+SL"),
              "serial_number",
              xbeeSerial(mcu.id, index),
            )}
            {address64(t("보낼 주소 DH+DL"), "destination", "0".repeat(16))}
            {info.zigbee && (
              <label className="wide">
                {t("네트워크 역할 CE")}
                <select
                  value={radio.coordinator ? 1 : 0}
                  onChange={(e) =>
                    save({ ...radio, coordinator: e.target.value === "1" })
                  }
                >
                  <option value={0}>{t("0 · 참여")}</option>
                  <option value={1}>
                    {t("1 · 코디네이터 (네트워크 생성)")}
                  </option>
                </select>
              </label>
            )}
            <label className="wide">
              {t("동작 방식 AP")}
              <select
                value={radio.api ?? 0}
                onChange={(e) => {
                  const api = ([0, 1, 2] as const).find(
                    (n) => n === Number(e.target.value),
                  );
                  if (api !== undefined) save({ ...radio, api });
                }}
              >
                <option value={0}>{t("0 · 그대로 전송")}</option>
                <option value={1}>{t("1 · API 프레임")}</option>
                <option value={2}>{t("2 · API 프레임, 이스케이프")}</option>
              </select>
            </label>
            {!!radio.api && (
              <label>
                {t("받은 데이터 형식 AO")}
                <select
                  value={radio.output ?? 2}
                  onChange={(e) =>
                    save({ ...radio, output: e.target.value === "0" ? 0 : 2 })
                  }
                >
                  <option value={2}>2 · 0x80, 0x81</option>
                  <option value={0}>0 · 0x90</option>
                </select>
              </label>
            )}
          </>
        )}
      </div>
      {info.spi && (
        <p className="muted">
          {t(
            "코드에 적은 핀 번호를 넣으세요. 주파수, 확산 계수 같은 설정은 코드가 켜질 때마다 칩에 직접 쓰므로 여기에 넣지 않습니다.",
          )}
        </p>
      )}
      {info.zigbee && (
        <p className="muted">
          {t(
            "한쪽 모듈만 코디네이터로 두고 PAN ID와 암호 키를 같게 맞추세요. PAN ID 0은 아무 네트워크에나 참여합니다. DH+DL이 0이면 코디네이터에게 보냅니다.",
          )}
        </p>
      )}
      {info.xbee && !info.zigbee && (
        <p className="muted">
          {t(
            "주소는 모듈 뒷면이나 XCTU에서 확인하세요. DH+DL에 상대 모듈의 SH+SL을 넣거나, 모두에게 보내려면 FFFF를 넣으세요. MY가 FFFE이면 받는 쪽에 SH+SL이, 아니면 MY가 보낸 주소로 보입니다.",
          )}
        </p>
      )}
      <button type="button" onClick={() => save(null)}>
        {t("무선 모듈 연결 삭제")}
      </button>
    </fieldset>
  );
}
