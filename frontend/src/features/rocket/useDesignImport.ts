import { t } from "../../lib/i18n.ts";
import { useRef, useState } from "react";
import type { RocketDesign } from "../../lib/types";
import { useWorkspace } from "../../workspace";

const identical = (a: RocketDesign, b: RocketDesign) => a === b;

// A file picker may resolve after another project or edit has replaced the input.
export function useDesignImport() {
  const { design } = useWorkspace();
  const latest = useRef(design);
  latest.current = design;
  const active = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function open<T>(
    choose: () => Promise<T | null>,
    apply: (result: T) => void,
    /** Whether a design edited meanwhile can still take this result. */
    accepts = identical,
  ) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await choose();
      if (result == null) return;
      if (!accepts(latest.current, design))
        throw new Error(
          t("파일을 읽는 동안 설계가 바뀌었습니다. 다시 선택하세요."),
        );
      apply(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      active.current = false;
      setBusy(false);
    }
  }
  return { open, busy, error, clearError: () => setError("") };
}
