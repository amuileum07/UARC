import { useCallback, useEffect, useMemo, useState } from "react";
import { replaySource } from "./lib/replay";
import type { Workspace } from "./workspaceContexts";

export function useFlightPlayback(result: Workspace["result"]) {
  const [time, update] = useState(0);
  const [rate, setRate] = useState(1);
  const [playing, setPlaying] = useState(false);
  const replay = useMemo(
    () =>
      result
        ? replaySource(result.design, result.summary, result.telemetry)
        : null,
    [result],
  );
  const start = result?.summary.start_time_s ?? 0;
  const end = result?.summary.end_time_s ?? Infinity;
  const setTime = useCallback(
    (value: number) => {
      setPlaying(false);
      update(Math.min(end, Math.max(start, value)));
    },
    [start, end],
  );
  useEffect(() => {
    setTime(result?.summary.start_time_s ?? 0);
  }, [result, setTime]);
  useEffect(() => {
    if (!playing || !result) return;
    let last = performance.now(),
      id: number;
    const tick = (now: number) => {
      const dt = Math.max(0, now - last) / 1000;
      last = now;
      update((old) => Math.min(end, old + dt * rate));
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing, rate, result, end]);
  useEffect(() => {
    if (time >= end) setPlaying(false);
  }, [end, time]);
  const toggle = useCallback(() => {
    if (time >= end) update(start);
    setPlaying((old) => !old);
  }, [time, end, start]);
  const frame = useMemo(() => replay?.sample(time) ?? null, [replay, time]);
  return useMemo(
    () => ({ time, setTime, rate, setRate, playing, toggle, replay, frame }),
    [time, setTime, rate, playing, toggle, replay, frame],
  );
}
