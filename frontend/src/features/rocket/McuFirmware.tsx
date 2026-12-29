import { useEffect, useRef, useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { currentLanguage, t, translateMessage } from "../../lib/i18n";
import {
  chooseGps,
  chooseMcuRadio,
  isMcuBoard,
  MCU_BOARDS,
  MCU_GPS,
  MCU_RADIOS,
  MCU_SERIAL_PORTS,
  newMcu,
  parsePins,
  schematicMcus,
} from "../../lib/mcu";
import type { FirmwareInventory, Mcu, McuSettings } from "../../lib/types";
import { useWorkspace } from "../../workspace";

const COMPILER_SETUP = {
  windows: "winget install BrechtSanders.WinLibs.POSIX.UCRT",
  macos: "xcode-select --install",
  linux: "sudo apt install g++",
};
const LORA_BAUDS = [
  1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200,
] as const;
const NOSE_AXES = ["+z", "-z", "+y", "-y", "+x", "-x"] as const;

/** Backend messages may add the compiler's own lines after the first one. */
function translateFirst(message: string) {
  const [first, ...rest] = message.split("\n");
  return [translateMessage(first), ...rest].join("\n");
}

function newId() {
  return crypto.randomUUID().replaceAll("-", "");
}

function PinSettings({
  settings,
  save,
}: {
  settings: McuSettings;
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
  function seconds(
    label: string,
    field: "earliest_s" | "latest_s",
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
  function port(label: string, field: "gps_serial" | "lora_serial") {
    const ports = Array.from(
      { length: MCU_SERIAL_PORTS[settings.board] },
      (_, i) => i + 1,
    );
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
  function onePin(
    label: string,
    field: "lora_m0_pin" | "lora_m1_pin" | "lora_aux_pin",
  ) {
    const value = settings[field];
    return pinField(
      label,
      value == null ? [] : [value],
      1,
    )(([pin]) => ({ [field]: pin ?? null }));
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
  const radio = settings.lora_model ?? "e220";
  return (
    <>
      <div className="mcu-pins">
        {pinField(
          t("사출 핀"),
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
      </div>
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
        {port(t("무선 모듈 포트"), "lora_serial")}
        {settings.lora_serial != null && (
          <>
            {model(t("무선 모듈 모델"), radio, MCU_RADIOS, chooseMcuRadio)}
            <label>
              {t("무선 모듈 속도 (baud)")}
              <select
                value={settings.lora_baud ?? 9600}
                onChange={(e) => {
                  const baud = LORA_BAUDS.find(
                    (b) => b === Number(e.target.value),
                  );
                  if (baud) save({ ...settings, lora_baud: baud });
                }}
              >
                {LORA_BAUDS.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
            {MCU_RADIOS[radio].pins && (
              <>
                {onePin(t("무선 모듈 M0 핀"), "lora_m0_pin")}
                {onePin(t("무선 모듈 M1 핀"), "lora_m1_pin")}
                {onePin(t("무선 모듈 AUX 핀"), "lora_aux_pin")}
              </>
            )}
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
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
          {seconds(t("최고점 기준 가장 이른 사출 (s)"), "earliest_s", -0.5)}
          {seconds(t("최고점 기준 가장 늦은 사출 (s)"), "latest_s", 2)}
        </div>
      </details>
    </>
  );
}

function TestResult({ mcu, open }: { mcu: Mcu; open: () => void }) {
  const result = mcu.result;
  if (!result) return null;
  const cases = result.cases ?? [];
  const failed = cases.filter((c) => !c.passed);
  const nominal = cases.find((c) => c.name === "nominal");
  return (
    <div className="mcu-result">
      <p role="status">
        {result.state === "error"
          ? t("시험하지 못함")
          : t(
              "{0} · {1}/{2}건 통과",
              result.state === "passed" ? t("통과") : t("미통과"),
              cases.length - failed.length,
              cases.length,
            )}
        {nominal?.offset_s != null &&
          t(
            " · 기본 비행 사출 최고점 {0} s",
            (nominal.offset_s < 0 ? "" : "+") + nominal.offset_s.toFixed(2),
          )}
      </p>
      {result.message && (
        <pre className="mcu-output" role="alert">
          {translateFirst(result.message)}
        </pre>
      )}
      {failed.length > 0 && (
        <ul>
          {failed.map((c) => (
            <li key={c.name}>
              <strong>{translateMessage(c.label)}</strong>{" "}
              {c.issues.map(translateMessage).join(" · ")}
            </li>
          ))}
        </ul>
      )}
      {(result.modules ?? []).map((line) => (
        <p key={line}>{translateMessage(line)}</p>
      ))}
      {result.serial_text && (
        <details>
          <summary>{t("기본 비행의 Serial 출력")}</summary>
          <pre className="mcu-output">{result.serial_text}</pre>
        </details>
      )}
      {cases.length > 0 && (
        <p className="muted">
          {t(
            "{0}에 시험한 결과입니다. 로켓이나 코드를 바꾸면 다시 시험하세요.",
            new Date(result.finished_at).toLocaleString(currentLanguage()),
          )}
        </p>
      )}
      {cases.length > 0 && (
        <button type="button" onClick={open}>
          {t("보고서 열기")}
        </button>
      )}
    </div>
  );
}

export function McuFirmware() {
  const { design } = useWorkspace();
  const [inventory, setInventory] = useState<FirmwareInventory>();
  const [working, setBusy] = useState(false);
  const [testing, setTesting] = useState("");
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [board, setBoard] = useState<McuSettings["board"]>("teensy41");
  const busy = working || !!testing;
  const active = useRef(false);
  const stopped = useRef(false);
  const mounted = useRef(true);
  const mcus = inventory?.mcus ?? [];
  const offers = inventory ? schematicMcus(design.circuit, mcus) : [];
  const ready = mcus.filter((m) => m.folder);

  async function run(action: () => Promise<FirmwareInventory | null>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError("");
    try {
      const next = await action();
      if (!next || !mounted.current) return;
      setInventory(next);
      setTesting(next.testing ?? "");
    } catch (reason) {
      if (mounted.current)
        setError(reason instanceof Error ? reason.message : String(reason));
      // A rejected change must not leave the old text on screen as if saved.
      await desktopApi()
        .then((api) => api.firmware_inventory())
        .then((next) => mounted.current && setInventory(next))
        .catch(() => {});
    } finally {
      active.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  const reload = () =>
    run(async () => (await desktopApi()).firmware_inventory());

  // A test continues while another tab is open. The list then rejoins it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: load once per visit
  useEffect(() => {
    mounted.current = true;
    void reload();
    return () => {
      mounted.current = false;
      stopped.current = true;
    };
  }, []);
  useEffect(() => {
    if (!testing) return;
    const timer = window.setInterval(async () => {
      try {
        const api = await desktopApi();
        const status = await api.firmware_status();
        if (!mounted.current) return;
        setProgress(status);
        if (active.current || status) return;
        const next = await api.firmware_inventory();
        if (!mounted.current || active.current) return;
        setInventory(next);
        setTesting(next.testing ?? "");
      } catch {
        // The test call itself reports a transport error.
      }
    }, 500);
    return () => window.clearInterval(timer);
  }, [testing]);

  const save = (next: McuSettings) =>
    run(async () => (await desktopApi()).save_mcu(JSON.stringify(next)));

  function choose(id: string, added?: McuSettings) {
    return run(async () => {
      const api = await desktopApi();
      if (added) setInventory(await api.save_mcu(JSON.stringify(added)));
      return api.select_firmware_folder(id);
    });
  }

  function test(targets: Mcu[]) {
    stopped.current = false;
    return run(async () => {
      const input = JSON.stringify(design);
      try {
        for (const { settings } of targets) {
          if (stopped.current) break;
          setProgress("");
          setTesting(settings.id);
          const next = await (
            await desktopApi()
          ).test_firmware(settings.id, input);
          if (mounted.current) setInventory(next);
        }
      } finally {
        if (mounted.current) setTesting("");
      }
      return null;
    });
  }

  function progressText() {
    const [count, name] = progress.split(" · ");
    return name
      ? t("시험 중 · {0}번째 {1}", count, translateMessage(name))
      : t("PC용으로 컴파일하는 중…");
  }

  return (
    <section className="library-panel" aria-label={t("MCU 펌웨어 시험")}>
      <div className="library-line">
        <strong>{t("MCU 펌웨어 시험")}</strong>
        {ready.length > 1 && (
          <button
            type="button"
            className="primary"
            disabled={busy || !inventory?.compiler}
            onClick={() => void test(ready)}
          >
            {t("모두 시험")}
          </button>
        )}
      </div>
      <p className="muted">
        {t(
          "MCU마다 코드 폴더를 지정하면, 그 코드를 이 PC에서 실행해 현재 로켓의 비행에서 언제 낙하산을 펴는지 확인합니다. 코드는 PC 밖으로 보내지 않으며 보드에 업로드하지 않습니다.",
        )}
      </p>
      {inventory && !inventory.compiler && (
        <div className="notice warning">
          <p>
            {t(
              "코드를 실행하려면 C++ 컴파일러가 필요합니다. 터미널에서 아래 명령으로 설치하세요.",
            )}
          </p>
          <p>
            <code>{COMPILER_SETUP[inventory.platform]}</code>
          </p>
          <button type="button" disabled={busy} onClick={() => void reload()}>
            {t("다시 확인")}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mcu-output">
          {error}
        </p>
      )}
      {mcus.map((mcu) => {
        const { settings } = mcu;
        const running = testing === settings.id;
        return (
          <fieldset key={settings.id}>
            <legend>{settings.name}</legend>
            <div className="mcu-pins">
              <label>
                {t("이름")}
                <input
                  key={settings.name}
                  defaultValue={settings.name}
                  maxLength={64}
                  disabled={busy}
                  onBlur={(e) => {
                    const name = e.target.value.trim();
                    if (name && name !== settings.name)
                      void save({ ...settings, name });
                  }}
                />
              </label>
              <label>
                {t("보드")}
                <select
                  value={settings.board}
                  disabled={busy}
                  onChange={(e) => {
                    if (isMcuBoard(e.target.value))
                      void save({ ...settings, board: e.target.value });
                  }}
                >
                  {Object.entries(MCU_BOARDS).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="library-line">
              <span title={mcu.folder ?? undefined}>
                {mcu.folder
                  ? mcu.folder.split(/[\\/]/).filter(Boolean).at(-1)
                  : t("코드 폴더 없음")}
                {mcu.code && (
                  <small>
                    {" "}
                    {mcu.code === "flight"
                      ? t("클럽 비행 코드")
                      : t("Arduino 스케치")}
                  </small>
                )}
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() => void choose(settings.id)}
              >
                {mcu.folder ? t("폴더 변경") : t("코드 폴더 선택")}
              </button>
            </div>
            {mcu.code === "sketch" && (
              <fieldset className="mcu-setup" disabled={busy}>
                <legend>{t("핀 연결")}</legend>
                <PinSettings
                  settings={settings}
                  save={(next) => void save(next)}
                />
              </fieldset>
            )}
            {running ? (
              <>
                <p role="status">{progressText()}</p>
                <button
                  type="button"
                  onClick={() => {
                    stopped.current = true;
                    void desktopApi().then((api) => api.cancel_firmware());
                  }}
                >
                  {t("시험 취소")}
                </button>
              </>
            ) : (
              <TestResult
                mcu={mcu}
                open={() =>
                  void run(async () => {
                    await (
                      await desktopApi()
                    ).open_firmware_report(settings.id);
                    return null;
                  })
                }
              />
            )}
            {!running && (
              <div className="button-row">
                <button
                  type="button"
                  className="primary"
                  disabled={
                    busy ||
                    !inventory?.compiler ||
                    !mcu.folder ||
                    (mcu.code === "sketch" && !settings.deploy_pins?.length)
                  }
                  onClick={() => void test([mcu])}
                >
                  {t("시험 실행")}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void run(async () =>
                      (await desktopApi()).remove_mcu(settings.id),
                    )
                  }
                >
                  {t("목록에서 삭제")}
                </button>
              </div>
            )}
          </fieldset>
        );
      })}
      {offers.map((offer) => (
        <div className="library-line" key={offer.reference}>
          <span>
            {MCU_BOARDS[offer.board]}{" "}
            <small>
              {offer.reference === "Board"
                ? t("회로도")
                : t("회로도 {0}", offer.reference ?? "")}
            </small>
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              const id = newId();
              void choose(id, { ...offer, id });
            }}
          >
            {t("코드 폴더 선택")}
          </button>
        </div>
      ))}
      <div className="library-line">
        <select
          aria-label={t("추가할 보드")}
          value={board}
          disabled={busy}
          onChange={(e) => {
            if (isMcuBoard(e.target.value)) setBoard(e.target.value);
          }}
        >
          {Object.entries(MCU_BOARDS).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={busy || !inventory}
          onClick={() => void save(newMcu(newId(), board, mcus))}
        >
          {t("MCU 추가")}
        </button>
      </div>
    </section>
  );
}
