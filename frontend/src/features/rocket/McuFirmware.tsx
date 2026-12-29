import { useEffect, useRef, useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { currentLanguage, t, translateMessage } from "../../lib/i18n";
import {
  chooseBoard,
  isMcuBoard,
  MCU_BOARDS,
  newMcu,
  schematicMcus,
} from "../../lib/mcu";
import type { Site } from "../../lib/mcu";
import type { FirmwareInventory, Mcu, McuSettings } from "../../lib/types";
import { useWorkspace } from "../../workspace";
import { GroundPlace } from "./GroundPlace";
import { PinSettings } from "./McuPins";

const COMPILER_SETUP = {
  windows: "winget install BrechtSanders.WinLibs.POSIX.UCRT",
  macos: "xcode-select --install",
  linux: "sudo apt install g++",
};

/** Backend messages may add the compiler's own lines after the first one. */
function translateFirst(message: string) {
  const [first, ...rest] = message.split("\n");
  return [translateMessage(first), ...rest].join("\n");
}

function newId() {
  return crypto.randomUUID().replaceAll("-", "");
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
          <summary>
            {mcu.settings.site === "ground"
              ? t("지상국의 Serial 출력")
              : t("기본 비행의 Serial 출력")}
          </summary>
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
  const [rejected, setRejected] = useState(0);
  const [boards, setBoards] = useState<Record<Site, McuSettings["board"]>>({
    rocket: "teensy41",
    ground: "esp32",
  });
  const busy = working || !!testing;
  const active = useRef(false);
  const stopped = useRef(false);
  const mounted = useRef(true);
  const mcus = inventory?.mcus ?? [];
  const station = design.ground_station;
  const rockets = mcus.filter((m) => m.settings.site !== "ground");
  const parachutes = design.components.filter(
    (c) => c.component_type === "parachute",
  ).length;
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
      if (mounted.current) setRejected((n) => n + 1);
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

  function card(mcu: Mcu) {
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
                  void save(chooseBoard(settings, e.target.value));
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
        {settings.site === "ground" && rockets.length > 1 && (
          <label className="field">
            {t("통신할 로켓 MCU")}
            <select
              value={settings.partner ?? ""}
              disabled={busy}
              onChange={(e) =>
                void save({ ...settings, partner: e.target.value || null })
              }
            >
              <option value="">{t("선택하세요")}</option>
              {rockets.map((m) => (
                <option key={m.settings.id} value={m.settings.id}>
                  {m.settings.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {mcu.code === "sketch" && (
          <fieldset className="mcu-setup" disabled={busy}>
            <legend>{t("핀 · 무선 연결")}</legend>
            <PinSettings
              key={rejected}
              settings={settings}
              parachutes={parachutes}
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
                await (await desktopApi()).open_firmware_report(settings.id);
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
                (settings.site === "ground"
                  ? !station || !rockets.length
                  : mcu.code === "sketch" && !settings.deploy_pins?.length)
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
  }

  function boardList(site: Site, circuit: typeof design.circuit) {
    const listed = mcus.filter((m) => (m.settings.site ?? "rocket") === site);
    return (
      <>
        {listed.map(card)}
        {(inventory ? schematicMcus(circuit, mcus, site) : []).map((offer) => (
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
            aria-label={
              site === "ground" ? t("추가할 지상국 보드") : t("추가할 보드")
            }
            value={boards[site]}
            disabled={busy}
            onChange={(e) => {
              const board = e.target.value;
              if (isMcuBoard(board))
                setBoards((old) => ({ ...old, [site]: board }));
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
            onClick={() => void save(newMcu(newId(), boards[site], mcus, site))}
          >
            {site === "ground" ? t("지상국 MCU 추가") : t("MCU 추가")}
          </button>
        </div>
      </>
    );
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
      {boardList("rocket", design.circuit)}
      <GroundPlace />
      {(station || mcus.length > rockets.length) &&
        boardList("ground", station?.circuit)}
    </section>
  );
}
