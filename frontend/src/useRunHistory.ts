import { useCallback, useEffect, useState } from "react";
import { desktopApi } from "./lib/bridge";
import { watchHistory } from "./lib/history";
import { telemetryColumns } from "./lib/telemetry";
import type { RunRecord, SavedDesignRecord } from "./lib/types";
import type { Workspace } from "./workspaceContexts";

interface UseRunHistoryOptions {
  act: Workspace["act"];
  fieldIssue: Workspace["fieldIssue"];
  onRunSelected: () => void;
}

export function useRunHistory({
  act,
  fieldIssue,
  onRunSelected,
}: UseRunHistoryOptions) {
  const [saved, setSaved] = useState<SavedDesignRecord[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedRun, setSelectedRun] = useState("");
  const [resultView, setResultView] = useState(0);
  const [result, setResult] = useState<Workspace["result"]>(null);

  useEffect(
    () =>
      watchHistory(
        (history, documents) => {
          // Both IPC lists are capped at 50 flat metadata records.
          setRuns((old) =>
            JSON.stringify(old) === JSON.stringify(history) ? old : history,
          );
          setSaved((old) =>
            JSON.stringify(old) === JSON.stringify(documents) ? old : documents,
          );
          fieldIssue("history", "");
        },
        (error) => fieldIssue("history", String(error)),
      ),
    [fieldIssue],
  );

  const selectedState = runs.find((r) => r.run_id === selectedRun)?.state;

  useEffect(() => {
    setResult(null);
    if (!selectedRun || selectedState !== "succeeded") return;
    let active = true;
    void act(async () => {
      const api = await desktopApi();
      const [snapshot, summary, telemetry, report] = await Promise.all([
        api.get_design(selectedRun),
        api.get_summary(selectedRun),
        api.get_telemetry(
          selectedRun,
          JSON.stringify({
            columns: telemetryColumns,
            max_points: 2000,
            instruments: true,
          }),
        ),
        // Older runs may have no saved geometry. Keep their numerical replay usable.
        api.get_design_report(selectedRun).catch(() => null),
      ]);
      const multistage =
        summary.stages?.length || summary.tethers?.length
          ? await api
              .get_multistage_telemetry(selectedRun, 1500)
              .catch(() => null)
          : null;
      if (active) {
        setResult({
          runId: selectedRun,
          design: snapshot,
          summary,
          telemetry,
          report,
          multistage,
        });
      }
    });
    return () => {
      active = false;
    };
  }, [selectedRun, selectedState, act]);

  const selectRun = useCallback(
    (id: string) => {
      setSelectedRun(id);
      onRunSelected();
      setResultView((value) => value + 1);
    },
    [onRunSelected],
  );

  const selectedResult =
    result?.runId === selectedRun && selectedState === "succeeded"
      ? result
      : null;

  return {
    saved,
    runs,
    setRuns,
    selectedRun,
    selectedState,
    resultView,
    selectRun,
    selectedResult,
  };
}
