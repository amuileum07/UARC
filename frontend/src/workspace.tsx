import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { desktopApi, previewDesign, submitDesign } from "./lib/bridge";
import {
  componentRemovalIssue,
  editDesign,
  removeDesignComponent,
} from "./lib/edit";
import type { InputSchema } from "./lib/forms";
import { previewQueue } from "./lib/preview";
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

export function WorkspaceProvider({
  initial,
  schema,
  children,
}: {
  initial: RocketDesign;
  schema: InputSchema;
  children: ReactNode;
}) {
  const [design, setDesign] = useState(() =>
    editDesign(initial, ["environment"], initial.environment),
  );
  const latest = useRef(design);
  latest.current = design;
  const [preview, setPreview] = useState<Workspace["preview"]>(null);
  const [previewState, setPreviewState] =
    useState<Workspace["previewState"]>("pending");
  const [selection, setSelectedComponent] = useState(initial.components[0].id);
  const [propertiesView, setPropertiesView] = useState(0);
  const [geometryField, setGeometryField] = useState<string[] | null>(null);
  const setSelection = useCallback((id: string) => {
    setSelectedComponent(id);
    setGeometryField(null);
    // Re-selecting the same component must also reveal its properties tab.
    setPropertiesView((value) => value + 1);
  }, []);
  const [dirty, setDirty] = useState(false);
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
    queue.push(design);
    setPreviewState("pending");
  }, [design, queue]);
  useEffect(() => () => queue.dispose(), [queue]);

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
    setDesign,
    setDirty,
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

  const edit = useCallback((path: string[], value: unknown) => {
    setDesign((old) => editDesign(old, path, value));
    setDirty(true);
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
      setDesign((old) => removeDesignComponent(old, id));
      setSelection(remaining[Math.min(index, remaining.length - 1)].id);
      setDirty(true);
      fieldIssue("action", "");
    },
    [fieldIssue, setSelection],
  );

  const replace: Workspace["replace"] = useCallback(
    (value: RocketDesign, isSaved = false, stepAction?: "apply" | "run") => {
      if (dirty && !window.confirm("저장하지 않은 편집 내용을 바꿀까요?"))
        return;
      // A STEP conversion keeps the current site and pending weather requests.
      if (!stepAction) resetForDesign(value);
      const normalized = editDesign(value, ["environment"], value.environment);
      importedRun.current = stepAction === "run" ? normalized : null;
      setPreviewState("pending");
      setDesign(normalized);
      setDirty(!isSaved || normalized.environment !== value.environment);
      setSelection(stepAction ? "assembly" : value.components[0].id);
      setMapMode("design");
      setPickingSite(false);
    },
    [dirty, resetForDesign, setSelection],
  );

  const save = useCallback(
    () =>
      act(async () => {
        if (Object.keys(problems).some((key) => key.startsWith("field:")))
          throw new Error("편집 중인 입력을 적용하거나 수정한 뒤 저장하세요.");
        const snapshot = design;
        await (await desktopApi()).save_design(JSON.stringify(snapshot));
        if (latest.current === snapshot) setDirty(false);
      }),
    [act, design, problems],
  );

  const run = useCallback(
    () =>
      act(async () => {
        if (pendingRun.current) return;
        if (elevationIssue) throw new Error(terrainAutoError || elevationIssue);
        if (automaticWeatherRequest(design.environment))
          throw new Error(
            problems.weather ||
              "기상 자료를 자동 갱신 중입니다. 완료한 뒤 실행하세요.",
          );
        if (
          terrainBusy ||
          terrainAutoBusy ||
          (terrainSource === "aws" &&
            !terrainAutoError &&
            defaultTerrainRequest(
              design.environment,
              terrainArea.radius_m,
              terrainArea.spacing_m,
            ))
        )
          throw new Error(
            "계산용 지형을 가져오는 중입니다. 완료한 뒤 실행하세요.",
          );
        if (
          previewState !== "ready" ||
          Object.keys(problems).some((k) => k.startsWith("field:"))
        )
          throw new Error("입력과 미리보기를 먼저 확인해 주세요.");
        pendingRun.current = true;
        try {
          const record = await submitDesign(design);
          setRuns((old) => [record, ...old]);
          selectRun(record.run_id);
        } finally {
          pendingRun.current = false;
        }
      }),
    [
      act,
      elevationIssue,
      terrainAutoError,
      design,
      problems,
      terrainBusy,
      terrainAutoBusy,
      terrainSource,
      terrainArea,
      previewState,
      selectRun,
      setRuns,
    ],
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
      removeComponent,
      replace,
      dirty,
      problems,
      fieldIssue,
      act,
      save,
      run,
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
      removeComponent,
      replace,
      dirty,
      problems,
      fieldIssue,
      act,
      save,
      run,
      saved,
    ],
  );
  const environment = useMemo(
    () => ({
      environment: design.environment,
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
