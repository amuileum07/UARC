import { useEffect, useState } from "react";
import { desktopApi } from "../../lib/bridge";
import { t, translateMessage } from "../../lib/i18n";

/** Shows the first-use download of the STEP reader while an import is busy. */
export function InstallProgress({ busy }: { busy: boolean }) {
  const [status, setStatus] = useState("");
  const [cancelled, setCancelled] = useState(false);
  useEffect(() => {
    if (!busy) return;
    let current = true;
    const timer = window.setInterval(async () => {
      try {
        const text = await (await desktopApi()).import_status();
        if (current) setStatus(text);
      } catch {
        // The import promise reports any transport error.
      }
    }, 500);
    return () => {
      current = false;
      window.clearInterval(timer);
      setStatus("");
      setCancelled(false);
    };
  }, [busy]);
  if (!status) return null;
  return (
    <>
      <p role="status">{translateMessage(status)}</p>
      <button
        type="button"
        disabled={cancelled}
        onClick={() => {
          setCancelled(true);
          void desktopApi()
            .then((api) => api.cancel_import())
            .catch(() => setCancelled(false));
        }}
      >
        {t("설치 취소")}
      </button>
    </>
  );
}
