import { t } from "../lib/i18n";
import { useEffect, useRef } from "react";
import { panelTitles } from "../lib/panels";
import type { PanelId } from "../lib/panels";

function close(menu: HTMLDetailsElement | null) {
  if (menu) menu.open = false;
}

export function ViewMenu({ open }: { open: (id: PanelId) => void }) {
  const menu = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !menu.current?.contains(event.target))
        close(menu.current);
    };
    // Capture, because docked tabs and canvases handle their own pointer events.
    window.addEventListener("pointerdown", outside, true);
    return () => window.removeEventListener("pointerdown", outside, true);
  }, []);
  return (
    <details
      className="view-menu"
      ref={menu}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !menu.current?.open) return;
        close(menu.current);
        menu.current.querySelector("summary")?.focus();
      }}
    >
      <summary>{t("보기")}</summary>
      <div>
        {(Object.keys(panelTitles) as PanelId[]).map((id) => (
          <button
            type="button"
            key={id}
            onClick={() => {
              open(id);
              close(menu.current);
            }}
          >
            {t(panelTitles[id])}
          </button>
        ))}
      </div>
    </details>
  );
}
