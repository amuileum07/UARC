import { createContext, useContext } from "react";
import { useFlightPlayback } from "./useFlightPlayback";
import type { ReactNode } from "react";
import type { ElevationCheck } from "./lib/bridge";
import type { InputSchema } from "./lib/forms";
import type { RunStatus } from "./lib/runStatus";
import type {
  DesignPreview,
  DesignReport,
  FlightSummary,
  MultiStageTelemetry,
  RocketDesign,
  RunRecord,
  SavedDesignRecord,
  TelemetryResult,
  TerrainRequest,
  TerrainImportOptions,
} from "./lib/types";

export interface Workspace {
  schema: InputSchema;
  design: RocketDesign;
  preview: { design: RocketDesign; result: DesignPreview } | null;
  /** "empty" while no body, nose or fin gives the rocket a shape. */
  previewState: "empty" | "pending" | "ready" | "invalid";
  selection: string;
  propertiesView: number;
  geometryField: string[] | null;
  setGeometryField: (path: string[] | null) => void;
  setSelection: (id: string) => void;
  /** Set one field; typing in the same text field is one undo step. */
  edit: (path: string[], value: unknown) => void;
  /** Apply a compound change as one undo step. */
  change: (update: (design: RocketDesign) => RocketDesign) => void;
  undo: () => void;
  redo: () => void;
  canUndo: boolean;
  canRedo: boolean;
  /** The focused text field has already changed the design. */
  typing: boolean;
  removeComponent: (id: string) => void;
  replace: (
    design: RocketDesign,
    saved?: boolean,
    stepAction?: "apply" | "run",
  ) => void;
  dirty: boolean;
  problems: Record<string, string>;
  fieldIssue: (id: string, message: string) => void;
  act: (operation: () => Promise<void>, problem?: string) => Promise<void>;
  save: () => Promise<void>;
  run: () => Promise<void>;
  runStatus: RunStatus;
  saved: SavedDesignRecord[];
  runs: RunRecord[];
  selectedRun: string;
  selectedRunState: RunRecord["state"] | undefined;
  resultView: number;
  selectRun: (id: string) => void;
  result: {
    runId: string;
    design: RocketDesign;
    summary: FlightSummary;
    telemetry: TelemetryResult;
    report?: DesignReport | null;
    multistage?: MultiStageTelemetry | null;
  } | null;
  elevation: ElevationCheck | null;
  elevationIssue: string;
  weatherBusy: boolean;
  terrainBusy: boolean;
  terrainSource: NonNullable<TerrainRequest["provider"]>;
  setTerrainSource: (source: NonNullable<TerrainRequest["provider"]>) => void;
  terrainAutoError: string;
  terrainArea: { radius_m: number; spacing_m: number };
  setTerrainArea: (area: { radius_m: number; spacing_m: number }) => void;
  loadTerrain: (
    options: Omit<TerrainRequest, "latitude" | "longitude">,
    local?: Omit<TerrainImportOptions, "area">,
  ) => Promise<void>;
  vworldKey: string;
  setVworldKey: (key: string) => void;
  mapMode: "design" | "result";
  setMapMode: (mode: "design" | "result") => void;
  pickingSite: boolean;
  setPickingSite: (picking: boolean) => void;
  placeSite: (latitude: number, longitude: number) => void;
}
type DesignWorkspace = Pick<
  Workspace,
  | "schema"
  | "design"
  | "preview"
  | "previewState"
  | "selection"
  | "propertiesView"
  | "geometryField"
  | "setGeometryField"
  | "setSelection"
  | "edit"
  | "change"
  | "undo"
  | "redo"
  | "canUndo"
  | "canRedo"
  | "typing"
  | "removeComponent"
  | "replace"
  | "dirty"
  | "problems"
  | "fieldIssue"
  | "act"
  | "save"
  | "run"
  | "runStatus"
  | "saved"
>;
type SimulationWorkspace = Pick<
  Workspace,
  | "runs"
  | "selectedRun"
  | "selectedRunState"
  | "resultView"
  | "selectRun"
  | "result"
>;
type EnvironmentWorkspace = Pick<
  Workspace,
  | "act"
  | "edit"
  | "elevation"
  | "elevationIssue"
  | "weatherBusy"
  | "terrainBusy"
  | "terrainSource"
  | "setTerrainSource"
  | "terrainAutoError"
  | "terrainArea"
  | "setTerrainArea"
  | "loadTerrain"
  | "vworldKey"
  | "setVworldKey"
  | "mapMode"
  | "setMapMode"
  | "pickingSite"
  | "setPickingSite"
  | "placeSite"
> & {
  environment: RocketDesign["environment"];
  groundStation: RocketDesign["ground_station"];
  weatherProblem: string;
  terrainProblem: string;
};
type WorkspaceActions = Pick<
  Workspace,
  "act" | "fieldIssue" | "replace" | "problems"
>;
export const DesignContext = createContext<DesignWorkspace | null>(null);
export const SimulationContext = createContext<SimulationWorkspace | null>(
  null,
);
export const EnvironmentContext = createContext<EnvironmentWorkspace | null>(
  null,
);
export const ActionsContext = createContext<WorkspaceActions | null>(null);
const PlaybackContext = createContext<ReturnType<
  typeof useFlightPlayback
> | null>(null);
export function useWorkspace() {
  const value = useContext(DesignContext);
  if (!value) throw new Error("Missing design workspace");
  return value;
}
export function useSimulation() {
  const value = useContext(SimulationContext);
  if (!value) throw new Error("Missing simulation workspace");
  return value;
}
export function useEnvironment() {
  const value = useContext(EnvironmentContext);
  if (!value) throw new Error("Missing environment workspace");
  return value;
}
export function useWorkspaceActions() {
  const value = useContext(ActionsContext);
  if (!value) throw new Error("Missing workspace actions");
  return value;
}
export function usePlayback() {
  const value = useContext(PlaybackContext);
  if (!value) throw new Error("Missing playback workspace");
  return value;
}
export function PlaybackProvider({ children }: { children: ReactNode }) {
  const { result } = useSimulation();
  const value = useFlightPlayback(result);
  return <PlaybackContext value={value}>{children}</PlaybackContext>;
}
