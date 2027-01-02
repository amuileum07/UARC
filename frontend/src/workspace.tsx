import { t, useLanguage } from "./lib/i18n";
import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import { desktopApi, previewDesign, submitDesign } from "./lib/bridge";
import { designHistory, startHistory } from "./lib/designHistory";
import {
  componentRemovalIssue,
  editDesign,
  hasAirframe,
  missingPart,
  removeDesignComponent,
} from "./lib/edit";
import type { InputSchema } from "./lib/forms";
import { previewQueue } from "./lib/preview";
import { runStatus as currentRunStatus } from "./lib/runStatus";
import { defaultTerrainRequest } from "./lib/terrain";
import type { RocketDesign } from "./lib/types";
import { automaticWeatherRequest } from "./lib/weather";
import { useEnvironmentSync } from "./useEnvironmentSync";
import { useRunHistory } from "./useRunHistory";
import {
  ActionsContext,
  DesignContext,
  EnvironmentContext,
  PlaybackProvider,
  SimulationContext,
} from "./workspaceContexts";
import type { Workspace } from "./workspaceContexts";
export {
  useWorkspace,
  useWorkspaceActions,
  useSimulation,
  useEnvironment,
  usePlayback,
} from "./workspaceContexts";

function isTextEntry(
  element: Element | null,
): element is HTMLInputElement | HTMLTextAreaElement {
  return (
    element instanceof HTMLTextAreaElement ||
    (element instanceof HTMLInputElement &&
      ["text", "search"].includes(element.type))
  );
}

export function WorkspaceProvider({
  initial,
  schema,
  children,
}: {
  initial: RocketDesign;
  schema: InputSchema;
  children: ReactNode;
}) {
  const [history, dispatch] = useReducer(designHistory, initial, (value) =>
    startHistory(
      editDesign(value, ["environment"], value.environment),
      value.components[0]?.id ?? "assembly",
    ),
  );
  const { design, selection } = history.present;
  const dirty = design !== history.saved;
  const latest = useRef(design);
  latest.current = design;
  const [preview, setPreview] = useState<Workspace["preview"]>(null);
  const [previewState, setPreviewState] =
    useState<Workspace["previewState"]>("pending");
  const [propertiesView, setPropertiesView] = useState(0);
  const [geometryField, setGeometryField] = useState<string[] | null>(null);
  const setSelection = useCallback((id: string) => {
    dispatch({ type: "select", selection: id });
    setGeometryField(null);
    // Re-selecting the same component must also reveal its properties tab.
    setPropertiesView((value) => value + 1);
  }, []);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [mapMode, setMapMode] = useState<"design" | "result">("design");
  const [pickingSite, setPickingSite] = useState(false);
  const pendingRun = useRef(false);
  const importedRun = useRef<RocketDesign | null>(null);

  const fieldIssue = useCallback(
    (key: string, message: string) =>
      setProblems((old) => {
        if ((old[key] || "") === message) return old;
        const next = { ...old };
        if (message) next[key] = message;
        else delete next[key];
        return next;
      }),
    [],
  );

  const act = useCallback(
    async (operation: () => Promise<void>, problem = "action") => {
      fieldIssue(problem, "");
      try {
        await operation();
      } catch (error) {
        fieldIssue(
          problem,
          error instanceof Error ? error.message : String(error),
        );
      }
    },
    [fieldIssue],
  );

  const queue = useMemo(
    () =>
      previewQueue(
        async (input: RocketDesign) => ({
          design: input,
          result: await previewDesign(input),
        }),
        (value) => {
          setPreview(value);
          setPreviewState("ready");
          fieldIssue("preview", "");
        },
        (error) => {
          setPreviewState("invalid");
          fieldIssue("preview", String(error));
        },
      ),
    [fieldIssue],
  );
  useEffect(() => {
    if (hasAirframe(design)) {
      queue.push(design);
      setPreviewState("pending");
      return;
    }
    // Nothing to calculate yet; the previous rocket must not stay on screen.
    queue.clear();
    setPreview(null);
    setPreviewState("empty");
    fieldIssue("preview", "");
  }, [design, queue, fieldIssue]);
  useEffect(() => () => queue.dispose(), [queue]);

  const change: Workspace["change"] = useCallback(
    (update) => dispatch({ type: "change", update }),
    [],
  );
  const applyAutomatic = useCallback(
    (update: (design: RocketDesign) => RocketDesign) =>
      dispatch({ type: "automatic", update }),
    [],
  );
  const onRunSelected = useCallback(() => {
    setMapMode("result");
    setPickingSite(false);
  }, []);
  const {
    saved,
    runs,
    setRuns,
    selectedRun,
    selectedState,
    resultView,
    selectRun,
    selectedResult,
  } = useRunHistory({ act, fieldIssue, onRunSelected });

  const weatherProblem = problems.weather || "";
  const terrainProblem = problems.terrain || "";
  const envSync = useEnvironmentSync({
    initial,
    environment: design.environment,
    latest,
    change,
    applyAutomatic,
    setMapMode,
    setPickingSite,
    act,
    fieldIssue,
    weatherProblem,
  });
  const {
    elevation,
    elevationIssue,
    weatherBusy,
    terrainBusy,
    terrainAutoBusy,
    terrainSource,
    changeTerrainSource,
    terrainAutoError,
    terrainArea,
    setTerrainArea,
    loadTerrain,
    vworldKey,
    setVworldKey,
    placeSite,
    resetForDesign,
  } = envSync;

  const terrainPending =
    terrainBusy ||
    terrainAutoBusy ||
    (terrainSource === "aws" &&
      !terrainAutoError &&
      !!defaultTerrainRequest(
        design.environment,
        terrainArea.radius_m,
        terrainArea.spacing_m,
      ));
  const weatherStale = !!automaticWeatherRequest(design.environment);
  const missing = missingPart(design);
  const language = useLanguage();
  // biome-ignore lint/correctness/useExhaustiveDependencies: the message is translated, so it must be rebuilt for a new language.
  const runStatus = useMemo(
    () =>
      currentRunStatus({
        problems,
        previewState,
        missing,
        elevationIssue,
        terrainBusy: terrainPending,
        terrainError: terrainAutoError,
        weatherStale,
      }),
    [
      problems,
      previewState,
      missing,
      elevationIssue,
      terrainPending,
      terrainAutoError,
      weatherStale,
      language,
    ],
  );
  // Drop a refused run's alert once the inputs it described have changed.
  useEffect(() => {
    if (runStatus.message) fieldIssue("run", "");
  }, [runStatus.message, fieldIssue]);

  const edit = useCallback((path: string[], value: unknown) => {
    dispatch({
      type: "change",
      update: (old) => editDesign(old, path, value),
      typing: isTextEntry(document.activeElement) ? path.join(".") : undefined,
    });
    if (path[0] === "environment") setMapMode("design");
  }, []);

  const removeComponent = useCallback(
    (id: string) => {
      const current = latest.current;
      const issue = componentRemovalIssue(current, id);
      if (issue) {
        fieldIssue("action", issue);
        return;
      }
      const index = current.components.findIndex(
        (component) => component.id === id,
      );
      const remaining = current.components.filter(
        (component) => component.id !== id,
      );
      change((old) => removeDesignComponent(old, id));
      setSelection(
        remaining[Math.min(index, remaining.length - 1)]?.id ?? "assembly",
      );
      fieldIssue("action", "");
    },
    [change, fieldIssue, setSelection],
  );

  const travel = useCallback((type: "undo" | "redo") => {
    // A focused number field keeps its own draft until it loses focus.
    if (isTextEntry(document.activeElement)) document.activeElement.blur();
    setGeometryField(null);
    dispatch({ type });
  }, []);
  const undo = useCallback(() => travel("undo"), [travel]);
  const redo = useCallback(() => travel("redo"), [travel]);
  useEffect(() => {
    const seal = () => dispatch({ type: "seal" });
    window.addEventListener("focusout", seal);
    return () => window.removeEventListener("focusout", seal);
  }, []);

  const replace: Workspace["replace"] = useCallback(
    (value: RocketDesign, isSaved = false, stepAction?: "apply" | "run") => {
      if (dirty && !window.confirm(t("저장하지 않은 편집 내용을 바꿀까요?")))
        return;
      // A STEP conversion keeps the current site and pending weather requests.
      if (!stepAction) resetForDesign(value);
      const normalized = editDesign(value, ["environment"], value.environment);
      importedRun.current = stepAction === "run" ? normalized : null;
      setPreviewState("pending");
      const unchanged = normalized.environment === value.environment;
      dispatch({
        type: "open",
        design: normalized,
        saved: isSaved && unchanged ? normalized : undefined,
      });
      setSelection((!stepAction && value.components[0]?.id) || "assembly");
      setMapMode("design");
      setPickingSite(false);
    },
    [dirty, resetForDesign, setSelection],
  );

  const save = useCallback(
    () =>
      act(async () => {
        if (Object.keys(problems).some((key) => key.startsWith("field:")))
          throw new Error(
            t("편집 중인 입력을 적용하거나 수정한 뒤 저장하세요."),
          );
        const snapshot = design;
        await (await desktopApi()).save_design(JSON.stringify(snapshot));
        dispatch({ type: "saved", design: snapshot });
      }),
    [act, design, problems],
  );

  const run = useCallback(
    () =>
      act(async () => {
        if (pendingRun.current) return;
        if (runStatus.state !== "ready") throw new Error(runStatus.message);
        pendingRun.current = true;
        try {
          const record = await submitDesign(design);
          setRuns((old) => [record, ...old]);
          selectRun(record.run_id);
        } finally {
          pendingRun.current = false;
        }
      }, "run"),
    [act, design, runStatus, selectRun, setRuns],
  );

  useEffect(() => {
    // Run only the exact design the user reviewed, once its own preview is ready.
    if (!importedRun.current) return;
    if (importedRun.current !== design || previewState === "invalid") {
      importedRun.current = null;
      return;
    }
    if (previewState === "ready" && preview?.design === design) {
      importedRun.current = null;
      void run();
    }
  }, [design, preview, previewState, run]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (dirty) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const simulation = useMemo(
    () => ({
      runs,
      selectedRun,
      selectedRunState: selectedState,
      resultView,
      selectRun,
      result: selectedResult,
    }),
    [runs, selectedRun, selectedState, resultView, selectRun, selectedResult],
  );
  const actions = useMemo(
    () => ({ act, fieldIssue, replace, problems }),
    [act, fieldIssue, replace, problems],
  );
  const designWorkspace = useMemo(
    () => ({
      schema,
      design,
      preview,
      previewState,
      selection,
      propertiesView,
      geometryField,
      setGeometryField,
      setSelection,
      edit,
      change,
      undo,
      redo,
      canUndo: history.past.length > 0,
      canRedo: history.future.length > 0,
      typing: history.typing !== null,
      removeComponent,
      replace,
      dirty,
      problems,
      fieldIssue,
      act,
      save,
      run,
      runStatus,
      saved,
    }),
    [
      schema,
      design,
      preview,
      previewState,
      selection,
      propertiesView,
      geometryField,
      setSelection,
      edit,
      change,
      undo,
      redo,
      history,
      removeComponent,
      replace,
      dirty,
      problems,
      fieldIssue,
      act,
      save,
      run,
      runStatus,
      saved,
    ],
  );
  const environment = useMemo(
    () => ({
      environment: design.environment,
      groundStation: design.ground_station,
      act,
      edit,
      elevation,
      elevationIssue,
      weatherBusy,
      weatherProblem,
      terrainProblem,
      terrainBusy: terrainBusy || terrainAutoBusy,
      terrainSource,
      setTerrainSource: changeTerrainSource,
      terrainAutoError,
      terrainArea,
      setTerrainArea,
      loadTerrain,
      vworldKey,
      setVworldKey,
      mapMode,
      setMapMode,
      pickingSite,
      setPickingSite,
      placeSite,
    }),
    [
      design.environment,
      design.ground_station,
      act,
      edit,
      elevation,
      elevationIssue,
      weatherBusy,
      weatherProblem,
      terrainProblem,
      terrainBusy,
      terrainAutoBusy,
      terrainSource,
      changeTerrainSource,
      terrainAutoError,
      terrainArea,
      setTerrainArea,
      loadTerrain,
      vworldKey,
      setVworldKey,
      mapMode,
      pickingSite,
      placeSite,
    ],
  );
  return (
    <ActionsContext value={actions}>
      <DesignContext value={designWorkspace}>
        <EnvironmentContext value={environment}>
          <SimulationContext value={simulation}>
            <PlaybackProvider>{children}</PlaybackProvider>
          </SimulationContext>
        </EnvironmentContext>
      </DesignContext>
    </ActionsContext>
  );
}
