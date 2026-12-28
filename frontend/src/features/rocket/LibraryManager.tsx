import { t } from "../../lib/i18n";
import { useRef, useState } from "react";
import { desktopApi, installLibrary } from "../../lib/bridge";
import type { LibraryInventory, LibraryRelease } from "../../lib/types";

type Source = "arduino" | "github" | "zip";
const LIBRARY_SOURCES = { arduino: "Arduino", github: "GitHub", zip: "ZIP" };
const SHA256_HEX = /^[0-9a-f]{64}$/;

function isSource(value: string): value is Source {
  return Object.hasOwn(LIBRARY_SOURCES, value);
}

function sourceFolder(directory: string, sha256: string) {
  const sep = directory.includes("\\") ? "\\" : "/";
  const base = directory.replace(/[\\/]+$/, "");
  return `${base}${sep}packages${sep}${sha256}${sep}source`;
}

export function LibraryManager() {
  const [inventory, setInventory] = useState<LibraryInventory>();
  const [busy, setBusy] = useState("");
  const busyRef = useRef(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [source, setSource] = useState<Source>("arduino");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<LibraryRelease[]>([]);
  const [repository, setRepository] = useState("");
  const [ref, setRef] = useState("");
  const [digest, setDigest] = useState("");

  async function reload() {
    setInventory(await (await desktopApi()).library_inventory());
  }

  async function run(status: string, action: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(status);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      busyRef.current = false;
      setBusy("");
    }
  }

  function install(action: () => Promise<LibraryRelease[]>) {
    void run(t("설치 중…"), async () => {
      let entries: LibraryRelease[] = [];
      let failed: unknown;
      let hasError = false;
      try {
        entries = await action();
      } catch (err) {
        failed = err;
        hasError = true;
      }
      // A multi-library download may have completed only part of the set.
      try {
        await reload();
      } catch (reloadError) {
        if (!hasError) throw reloadError;
      }
      if (hasError) throw failed;
      if (entries.length)
        setMessage(t("{0} 설치 확인", entries.map((r) => r.name).join(", ")));
    });
  }

  function search() {
    void run(t("Arduino 목록 검색 중…"), async () => {
      setResults([]);
      const rows = await (await desktopApi()).search_libraries(query.trim());
      setResults(rows);
      if (!rows.length)
        setMessage(t("검색 결과가 없습니다. 이름과 버전을 확인하세요."));
    });
  }

  const installed = new Set(inventory?.installed.map((r) => r.sha256));
  const invalidDigest = !!digest && !SHA256_HEX.test(digest);
  return (
    <details
      className="library-panel"
      onToggle={(e) => {
        if (e.currentTarget.open && !busyRef.current)
          void run(t("설치 목록 확인 중…"), reload);
      }}
    >
      <summary>{t("가상 하드웨어 · 라이브러리")}</summary>
      <p className="muted">
        {t(
          "PC에서 센서 레지스터와 LoRa·XBee 통신을 시험할 수 있습니다. 설치한 소스는 이 PC에 보관하며 일반 비행 계산에는 적용되지 않습니다.",
        )}
      </p>
      <fieldset disabled={!!busy}>
        <legend>{t("PC 벤치용 드라이버")}</legend>
        {inventory?.drivers.map((r) => (
          <div className="library-line" key={r.sha256}>
            <span>
              {r.name} <small>{r.version}</small>
            </span>
            <small>{installed.has(r.sha256) ? t("설치됨") : t("필요")}</small>
          </div>
        ))}
        {inventory?.ready ? (
          <p className="notice">
            {t("드라이버 4종 확인 완료. PC 벤치 빌드에서")}{" "}
            <code>--offline --virtual-drivers</code>
            {t("를 사용하세요.")}
          </p>
        ) : (
          <button
            type="button"
            className="primary"
            onClick={() => install(() => installLibrary({ source: "drivers" }))}
          >
            {t("드라이버 4종 설치")}
          </button>
        )}
      </fieldset>
      {inventory?.radio_driver && (
        <fieldset disabled={!!busy}>
          <legend>{t("통신 검증용 드라이버")}</legend>
          <div className="library-line">
            <span title={inventory.radio_driver.origin}>
              {inventory.radio_driver.name}{" "}
              <small>{inventory.radio_driver.version}</small>
            </span>
            {inventory.radio_ready ? (
              <small>{t("설치됨")}</small>
            ) : (
              <button
                type="button"
                onClick={() =>
                  install(() => installLibrary({ source: "radiolib" }))
                }
              >
                {t("RadioLib 설치")}
              </button>
            )}
          </div>
          <p className="muted">
            {t(
              "SX1262·SX1276 SPI 시험에 사용합니다. 센서 레지스터와 UART·XBee 시험은 추가 설치 없이 실행할 수 있습니다.",
            )}
          </p>
          <p className="muted">
            {t("소스의")} <code>backend</code> {t("폴더에서 실행할 명령")}
          </p>
          <code>
            uv run --locked python scripts/check_virtual_protocols.py
            {inventory.radio_ready ? " --radiolib" : ""}
          </code>
        </fieldset>
      )}
      <fieldset disabled={!!busy}>
        <legend>{t("외부 라이브러리 설치")}</legend>
        <label>
          {t("가져올 위치")}
          <select
            value={source}
            onChange={(e) => {
              if (!isSource(e.target.value)) return;
              setSource(e.target.value);
              setError("");
              setMessage("");
            }}
          >
            <option value="arduino">{t("Arduino 라이브러리 목록")}</option>
            <option value="github">{t("GitHub 공개 저장소")}</option>
            <option value="zip">{t("로컬 ZIP 파일")}</option>
          </select>
        </label>
        {source === "arduino" && (
          <>
            <label>
              {t("라이브러리 이름 또는 이름@버전")}
              <input
                value={query}
                placeholder={t("예: MPU9250@0.4.8")}
                maxLength={250}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setResults([]);
                }}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    query.trim() &&
                    !e.nativeEvent.isComposing
                  ) {
                    e.preventDefault();
                    search();
                  }
                }}
              />
            </label>
            <button type="button" disabled={!query.trim()} onClick={search}>
              {t("검색")}
            </button>
            {results.length > 0 && (
              <div className="library-results">
                {results.map(({ name, version, sha256, origin }) => (
                  <div className="library-line" key={sha256}>
                    <span title={origin}>
                      {name} <small>{version}</small>
                    </span>
                    <button
                      type="button"
                      aria-label={t("{0} {1} 설치", name, version)}
                      disabled={installed.has(sha256)}
                      onClick={() =>
                        install(() =>
                          installLibrary({
                            source: "arduino",
                            name,
                            version,
                            sha256,
                          }),
                        )
                      }
                    >
                      {installed.has(sha256) ? t("설치됨") : t("설치")}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
        {source === "github" && (
          <>
            <label>
              {t("저장소 주소")}
              <input
                value={repository}
                onChange={(e) => setRepository(e.target.value)}
                maxLength={220}
                placeholder="https://github.com/adafruit/Adafruit_BusIO"
              />
            </label>
            <label>
              {t("태그, 브랜치 또는 커밋")}
              <input
                value={ref}
                onChange={(e) => setRef(e.target.value)}
                maxLength={120}
                placeholder="1.17.4"
              />
            </label>
            <label>
              {t("ZIP의 SHA-256 (선택)")}
              <input
                value={digest}
                onChange={(e) =>
                  setDigest(e.target.value.replace(/\s+/g, "").toLowerCase())
                }
                aria-invalid={invalidDigest}
              />
              {invalidDigest && (
                <small className="field-error">
                  {t("64자리 16진수 SHA-256을 입력하세요.")}
                </small>
              )}
            </label>
            <button
              type="button"
              disabled={!repository.trim() || !ref.trim() || invalidDigest}
              onClick={() =>
                install(() =>
                  installLibrary({
                    source: "github",
                    repository: repository.trim(),
                    ref: ref.trim(),
                    sha256: digest || null,
                  }),
                )
              }
            >
              {t("GitHub에서 설치")}
            </button>
          </>
        )}
        {source === "zip" && (
          <>
            <p>
              {t(
                "library.properties 또는 library.json을 담은 ZIP을 선택하세요. 최대 32 MiB입니다.",
              )}
            </p>
            <button
              type="button"
              onClick={() =>
                install(async () => (await desktopApi()).select_library_zip())
              }
            >
              {t("ZIP 선택 및 설치")}
            </button>
          </>
        )}
        <p className="muted">
          {t(
            "일반 라이브러리는 의존성을 각각 설치하세요. 설치한 코드를 자동으로 빌드하거나 실행하지 않습니다.",
          )}
        </p>
      </fieldset>
      <div role="status">{busy || message}</div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      <div className="library-line">
        <strong>
          {t("설치 목록 {0}개", inventory?.installed.length ?? 0)}
        </strong>
        <button
          type="button"
          disabled={!!busy}
          onClick={() => void run(t("설치 목록 확인 중…"), reload)}
        >
          {t("새로고침")}
        </button>
      </div>
      {inventory?.installed.map((r) => (
        <details key={r.sha256}>
          <summary>
            {r.name} {r.version} · {LIBRARY_SOURCES[r.source]}
          </summary>
          <p>{r.origin}</p>
          <p>
            SHA-256 <code>{r.sha256}</code>
          </p>
          <p>
            {t("소스 폴더")}{" "}
            <code>{sourceFolder(inventory.directory, r.sha256)}</code>
          </p>
        </details>
      ))}
    </details>
  );
}
