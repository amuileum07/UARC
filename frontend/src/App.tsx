import { languageNames, setLanguage, t, useLanguage } from "./lib/i18n";
import type { Language } from "./lib/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { DockviewReact, themeLight } from "dockview-react";
import type {
  DockviewApi,
  DockviewReadyEvent,
  IDockviewPanelProps,
} from "dockview-react";
import type { FunctionComponent } from "react";
import { desktopApi } from "./lib/bridge";
import type { RocketDesign } from "./lib/types";
import type { InputSchema } from "./lib/forms";
import { stabilityIssue } from "./lib/stability";
import { missingPart } from "./lib/edit";
import { startingDesign } from "./lib/starter";
import { defaultLayout, ensurePanel, titlePanels } from "./lib/panels";
import type { PanelId } from "./lib/panels";
import {
  WorkspaceProvider,
  useWorkspace,
  useSimulation,
  useEnvironment,
} from "./workspace";
import { Explorer, Properties } from "./features/rocket/Editor";
import { RocketView } from "./features/rocket/RocketView";
import { EnvironmentEditor } from "./features/environment/Environment";
import { MapPanel } from "./features/environment/MapPanel";
import { Jobs, Results } from "./features/results/Results";
import { Alerts } from "./components/Alerts";
import { DesignJson } from "./components/DesignJson";
import { ProjectName } from "./components/ProjectName";
import { ViewMenu } from "./components/ViewMenu";

/** Dockview renders panels apart from the app, so each follows the language. */
function localized(Panel: FunctionComponent): FunctionComponent {
  return () => {
    useLanguage();
    return <Panel />;
  };
}

const panels: Record<PanelId, FunctionComponent<IDockviewPanelProps>> = {
  explorer: localized(Explorer),
  properties: localized(Properties),
  rocket: localized(RocketView),
  environment: localized(EnvironmentEditor),
  map: MapPanel,
  jobs: localized(Jobs),
  results: localized(Results),
  json: localized(DesignJson),
};
function Workspace() {
  const language = useLanguage();
  const w = { ...useWorkspace(), ...useSimulation(), ...useEnvironment() };
  const api = useRef<DockviewApi | null>(null);
  const subscription = useRef<{ dispose: () => void } | null>(null);
  const [layoutIssue, setLayoutIssue] = useState("");
  const ready = ({ api: dock }: DockviewReadyEvent) => {
    api.current = dock;
    let restored = false;
    try {
      const saved = localStorage.getItem("uarc-layout-v1");
      if (saved) {
        dock.fromJSON(JSON.parse(saved));
        restored = true;
      }
    } catch {
      setLayoutIssue(t("배치를 복원하지 못해 기본 배치를 사용합니다."));
    }
    if (restored) titlePanels(dock);
    else defaultLayout(dock);
    subscription.current = dock.onDidLayoutChange(() => {
      try {
        localStorage.setItem("uarc-layout-v1", JSON.stringify(dock.toJSON()));
      } catch {
        setLayoutIssue(t("배치를 저장할 수 없습니다."));
      }
    });
  };
  useEffect(() => () => subscription.current?.dispose(), []);
  useEffect(() => {
    document.documentElement.lang = language;
    if (api.current) titlePanels(api.current);
  }, [language]);
  const open = useCallback((id: PanelId) => {
    if (api.current) ensurePanel(api.current, id).api.setActive();
  }, []);
  useEffect(() => {
    if (w.propertiesView) open("properties");
  }, [w.propertiesView, open]);
  useEffect(() => {
    const current = api.current;
    if (!w.geometryField || !current) return;
    const properties = current.getPanel("properties");
    const rocket = ensurePanel(current, "rocket");
    // Keep the focused input visible even when the user docked both tabs together.
    if (properties && rocket.group === properties.group)
      rocket.api.moveTo({ group: properties.group, position: "left" });
    rocket.api.setActive();
  }, [w.geometryField]);
  useEffect(() => {
    if (w.pickingSite) open("map");
  }, [w.pickingSite, open]);
  useEffect(() => {
    if (!w.resultView) return;
    const current = api.current;
    if (!current) return;
    current.exitMaximizedGroup();
    const results = ensurePanel(current, "results");
    const map = ensurePanel(current, "map");
    if (map.group === results.group)
      map.api.moveTo({ group: results.group, position: "right" });
    map.api.setActive();
    results.api.setActive();
  }, [w.resultView]);
  const actions = useRef({
    save: w.save,
    run: w.run,
    undo: w.undo,
    redo: w.redo,
    typing: w.typing,
    setGeometryField: w.setGeometryField,
  });
  actions.current = {
    save: w.save,
    run: w.run,
    undo: w.undo,
    redo: w.redo,
    typing: w.typing,
    setGeometryField: w.setGeometryField,
  };
  useEffect(() => {
    // Text typed outside the design, such as a search or JSON draft, keeps the
    // browser's own undo.
    let draft: EventTarget | null = null;
    const input = (event: Event) => {
      draft = event.target;
    };
    const focus = () => {
      draft = null;
    };
    const travel = (event: KeyboardEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      const letter = event.key.toLowerCase();
      const redo = letter === "y" || (letter === "z" && event.shiftKey);
      if (!redo && letter !== "z") return;
      if (draft && draft === event.target && !actions.current.typing) return;
      event.preventDefault();
      if (redo) actions.current.redo();
      else actions.current.undo();
    };
    const key = (event: KeyboardEvent) => {
      travel(event);
      if (event.key === "Escape") actions.current.setGeometryField(null);
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        void actions.current.save();
      }
      if (event.key === "F5") {
        event.preventDefault();
        void actions.current.run();
      }
    };
    window.addEventListener("keydown", key);
    window.addEventListener("input", input);
    window.addEventListener("focusin", focus);
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("input", input);
      window.removeEventListener("focusin", focus);
    };
  }, []);
  const blocked = w.runStatus.state === "blocked" ? w.runStatus.message : "";
  const missing = missingPart(w.design);
  const caution =
    w.previewState === "ready" ? stabilityIssue(w.preview?.result) : "";
  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">UARC</div>
        <div className="project-title">
          <ProjectName />
          {w.dirty ? t(" · 수정됨") : ""}
        </div>
        <button
          type="button"
          disabled={!w.canUndo}
          onClick={w.undo}
          title="Ctrl+Z"
        >
          {t("실행 취소")}
        </button>
        <button
          type="button"
          disabled={!w.canRedo}
          onClick={w.redo}
          title="Ctrl+Y"
        >
          {t("다시 실행")}
        </button>
        <button type="button" onClick={() => void w.save()} title="Ctrl+S">
          {t("저장")}
        </button>
        {blocked && (
          <button
            type="button"
            id="run-issue"
            className="run-issue"
            title={
              missing
                ? t("{0} · 클릭하면 로켓 설계를 엽니다.", blocked)
                : t("{0} · 클릭하면 작업 · 문제를 엽니다.", blocked)
            }
            onClick={() => {
              if (!missing) open("jobs");
              else if (missing === "motor") w.setSelection("motor");
              else {
                open("explorer");
                open("rocket");
              }
            }}
          >
            {t("실행 불가 · {0}", blocked)}
          </button>
        )}
        {!blocked && caution && (
          <button
            type="button"
            id="stability-issue"
            className="run-issue"
            title={t("{0} · 클릭하면 로켓 설계를 엽니다.", caution)}
            onClick={() => open("rocket")}
          >
            {t("주의 · {0}", caution)}
          </button>
        )}
        <button
          type="button"
          className="primary"
          disabled={w.runStatus.state !== "ready"}
          aria-describedby={blocked ? "run-issue" : undefined}
          onClick={() => void w.run()}
          title="F5"
        >
          {t("↗ 시뮬레이션 실행")}
        </button>
      </header>
      <nav className="app-nav" aria-label={t("작업 공간")}>
        <button type="button" onClick={() => open("rocket")}>
          {t("설계")}
        </button>
        <button
          type="button"
          onClick={() => {
            w.setMapMode("design");
            open("environment");
            open("map");
          }}
        >
          {t("발사장")}
        </button>
        <button type="button" onClick={() => open("results")}>
          {t("분석")}
        </button>
        <ViewMenu open={open} />
        <button
          type="button"
          onClick={() => {
            if (api.current) defaultLayout(api.current);
          }}
        >
          {t("배치 초기화")}
        </button>
        <select
          className="language"
          aria-label="Language"
          value={language}
          onChange={(event) => setLanguage(event.target.value as Language)}
        >
          {Object.entries(languageNames).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
      </nav>
      <main className="dock-host">
        <DockviewReact
          components={panels}
          onReady={ready}
          theme={themeLight}
          getTabContextMenuItems={() => [
            "close",
            "closeOthers",
            "separator",
            "maximize",
          ]}
        />
      </main>
      <Alerts />
      <footer className="statusbar">
        <span>SI · m / kg / s</span>
        <span>{t("기체 좌표: tail → nose")}</span>
        <span>
          {w.design.environment.terrain_mode === "terrain"
            ? t("지형 지면")
            : t("평면 지면")}
        </span>
        <span aria-live="polite">
          {layoutIssue ||
            (blocked ? t("실행 불가 · {0}", blocked) : w.runStatus.message)}
        </span>
        <span>
          {t("{0} 실행 중", w.runs.filter((r) => r.state === "running").length)}
        </span>
      </footer>
    </div>
  );
}
export function App() {
  const [initial, setInitial] = useState<RocketDesign | null>(null);
  const [schema, setSchema] = useState<InputSchema | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    void desktopApi()
      .then((api) =>
        Promise.all([startingDesign(), api.get_config_schema("design")]),
      )
      .then(([design, definition]) => {
        if (active) {
          setInitial(design);
          setSchema(definition);
        }
      })
      .catch((reason) => {
        if (active) setError(String(reason));
      });
    return () => {
      active = false;
    };
  }, []);
  if (!initial || !schema)
    return (
      <main className="startup">
        <div className="brand">UARC</div>
        <h1>Rocket workspace</h1>
        <p role="status">
          {error || t("Python 계산 엔진에 연결하고 있습니다…")}
        </p>
        {error && (
          <p>
            {t("UARC 데스크톱 앱에서 실행하세요:")}{" "}
            <code>uv run uarc --dev-url http://localhost:5173</code>
          </p>
        )}
      </main>
    );
  return (
    <WorkspaceProvider initial={initial} schema={schema}>
      <Workspace />
    </WorkspaceProvider>
  );
}
